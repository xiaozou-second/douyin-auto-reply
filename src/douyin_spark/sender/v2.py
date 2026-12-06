import subprocess, re, urllib.parse, urllib.request, urllib.error, ssl, random, json, base64, time, uuid, sys, os, traceback
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
V2 = str(PROJECT_ROOT / 'assets' / 'v2')
ROOT = str(PROJECT_ROOT)
JARX = os.path.join(V2, 'jarx')
CP = os.pathsep.join([
    os.path.join(JARX, 'BOOT-INF', 'classes'),
    os.path.join(JARX, 'BOOT-INF', 'lib', '*'),
    os.path.join(V2, 'classes'),
])
TEMPLATE = os.path.join(V2, 'template.bin')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36 Edg/148.0.0.0'
STAGE_FILE = os.path.join(V2, '.send_stage')

# Stages completed before the send POST starts. A failure in one of these stages
# means nothing was dispatched, so the caller may retry the whole child safely.
PRE_SEND_STAGES = ('start', 'args', 'env', 'upload', 'token', 'guard')
PRE_SEND_OUTCOME = 'failed-before-dispatch'
UNKNOWN_OUTCOME = 'unknown-after-dispatch'

STAGE = 'start'
POST_ATTEMPTED = False


def set_stage(stage):
    global STAGE
    STAGE = stage
    try:
        with open(STAGE_FILE, 'w') as f:
            f.write(stage)
    except OSError:
        pass


def emit(payload):
    print(json.dumps(payload, ensure_ascii=True))
    sys.stdout.flush()


def fail(stage, message, outcome=PRE_SEND_OUTCOME):
    set_stage(stage)
    emit({'success': False, 'stage': stage, 'outcome': outcome, 'message': message[:500]})
    sys.exit(1)


def rv(b, p):
    v = 0; s = 0
    while p < len(b):
        x = b[p]; p += 1; v += (x & 0x7f) * 2 ** s; s += 7
        if not x & 0x80: break
    return v, p

def wv(v):
    out = bytearray()
    while True:
        b = v & 0x7f; v >>= 7
        if v: out.append(b | 0x80)
        else: out.append(b); break
    return bytes(out)

def parse(b):
    out = []; p = 0
    while p < len(b):
        s = p
        k, p = rv(b, p)
        f = k >> 3; w = k & 7
        if f == 0 or w not in (0,1,2,5): raise ValueError('bad field')
        if w == 0: v, p = rv(b, p); out.append([f, w, v])
        elif w == 1: p += 8; out.append([f, w, b[s+1:p]])
        elif w == 5: p += 4; out.append([f, w, b[s+1:p]])
        else:
            ln, p = rv(b, p); out.append([f, w, b[p:p+ln]]); p += ln
    return out

def enc(fl):
    out = bytearray()
    for f, w, val in fl:
        if w == 0: out += wv((f << 3) | 0) + wv(val)
        elif w == 1: out += wv((f << 3) | 1) + val
        elif w == 5: out += wv((f << 3) | 5) + val
        else: out += wv((f << 3) | 2) + wv(len(val)) + val
    return bytes(out)

def is_success_response(status, rb):
    """HTTP 200 plus field 4 == b'OK' is the only confirmed send-success envelope."""
    if status != 200:
        return False
    try:
        fl = parse(rb)
    except Exception:
        return False
    f4 = [x for x in fl if x[0] == 4 and x[1] == 2]
    return bool(f4 and f4[0][2] == b'OK')


def abogus(params):
    r = subprocess.run(['java', '-cp', CP, 'ABogusMain', params, UA], capture_output=True, text=True, timeout=90)
    for line in (r.stdout or '').splitlines():
        if line.startswith('AB '): return line[3:].strip()
    raise RuntimeError('abogus fail rc=%s err=%s' % (r.returncode, (r.stderr or '')[-200:]))


def load_env():
    env_path = os.path.join(ROOT, '.env')
    env = open(env_path, encoding='utf-8', errors='replace').read()
    cookie_match = re.search(r'^COOKIES_(\d+)=(.*)$', env, re.M)
    sid_match = re.search(r'^SESSIONID_(\d+)=(\S+)', env, re.M)
    if cookie_match is None:
        raise RuntimeError('COOKIES_<user_id> missing from .env')
    if sid_match is None:
        raise RuntimeError('SESSIONID_<user_id> missing from .env')
    if cookie_match.group(1) != sid_match.group(1):
        raise RuntimeError('COOKIES_ and SESSIONID_ user_id mismatch')
    cookie_str = cookie_match.group(2).strip()
    user_id = sid_match.group(1)
    session_id = sid_match.group(2).strip()
    d = {}
    for part in cookie_str.split(';'):
        part = part.strip()
        if '=' in part:
            k, v = part.split('=', 1); d[k] = v
    return cookie_str, user_id, session_id, d


def get_identity_token(cookie_str, ms):
    """Fetch the 20-minute identity token, retrying transient network failures."""
    last_error = None
    for attempt in range(1, 4):
        try:
            biz = ''.join(random.choice('0123456789abcdef') for _ in range(8))
            tparams = ('passport_jssdk_version=4.2.3&passport_jssdk_type=lite&is_from_ttaccountsdk=1&aid=6383'
                       '&language=zh&scene=web_im&auto_retry_req=0&skip_verify=false&identity_token_force_get_tag=0'
                       '&biz_trace_id=' + biz + '&id_token_version=1.2.10&msToken=' + urllib.parse.quote(ms, safe=''))
            tab = abogus(tparams)
            turl = 'https://www.douyin.com/passport/safe/get_identity_security_token/?' + tparams + '&a_bogus=' + urllib.parse.quote(tab, safe='')
            req = urllib.request.Request(turl, headers={'Cookie': cookie_str, 'User-Agent': UA, 'Referer': 'https://www.douyin.com/'})
            with urllib.request.urlopen(req, timeout=15, context=ssl.create_default_context()) as resp:
                body = resp.read().decode('utf-8', 'replace')
            tj = json.loads(body)
            data = tj.get('data') or {}
            token = data.get('identity_security_token')
            device_id = data.get('device_id')
            if not token or not device_id:
                raise RuntimeError('identity token response missing fields: ' + body[:200])
            return token, device_id
        except Exception as error:  # noqa: BLE001 - retried below
            last_error = error
            print('identity token attempt %d failed: %s: %s' % (attempt, type(error).__name__, error), file=sys.stderr)
            if attempt < 3:
                time.sleep(2 * attempt)
    raise RuntimeError('identity token failed after 3 attempts: %s: %s' % (type(last_error).__name__, last_error))


def main():
    global POST_ATTEMPTED
    set_stage('args')
    image = None; conv = None; short = None
    a = sys.argv[1:]
    for i in range(len(a)):
        if a[i] == '--image': image = a[i+1]
        elif a[i] == '--conv-id': conv = a[i+1]
        elif a[i] == '--short-id': short = int(a[i+1])
    if not image or not conv or short is None: fail('args', 'missing args')
    if not os.path.isfile(image): fail('args', 'image not found: ' + image)

    set_stage('env')
    try:
        cookie_str, user_id, sid, d = load_env()
        ms = d.get('ms_token', '')
        s_v_web_id = urllib.parse.unquote(d.get('s_v_web_id', ''))
        uifid = urllib.parse.unquote(d.get('UIFID', ''))
        ts_sign = json.loads(urllib.parse.unquote(d['bd_ticket_guard_tssign']))['value']
        ticket = urllib.parse.unquote(d['bd_ticket_guard_ticket'])
        pub_raw = json.loads(urllib.parse.unquote(d['bd_ticket_guard_pubKey']))['value']
    except Exception as error:
        fail('env', '%s: %s' % (type(error).__name__, error))

    set_stage('upload')
    with open(os.path.join(V2, 'upload-cfg.txt'), 'w') as f:
        for it in [sid, user_id, ms, s_v_web_id, s_v_web_id, uifid, cookie_str, image]:
            f.write(base64.b64encode(it.encode()).decode() + '\n')
    r = subprocess.run(['java', '-cp', CP, 'UploadOnly'], capture_output=True, text=True, timeout=300)
    ups = [l for l in (r.stdout or '').splitlines() if l.startswith('UPLOAD_OK|')]
    if not ups: fail('upload', 'upload failed: ' + ((r.stdout or '')[-300:] + ' ' + (r.stderr or '')[-300:]))
    iw, ih, isize, md5, skey, uri = ups[-1].split('|')[1:7]

    set_stage('token')
    tok, device_id = get_identity_token(cookie_str, ms)

    raw = open(TEMPLATE, 'rb').read()
    top = parse(raw)
    new_cmid = str(uuid.uuid4())
    now_ms = str(int(time.time() * 1000)) + '.0000'
    p8 = [x for x in top if x[0] == 8][0]
    inner8 = parse(p8[2])
    p100 = [x for x in inner8 if x[0] == 100][0]
    nested = parse(p100[2])

    def fix_nested(fl):
        out = []
        for f, w, val in fl:
            if w == 2:
                try: s = val.decode('utf-8')
                except UnicodeDecodeError: s = None
                if s is not None:
                    if s.startswith('0:1:'):
                        out.append([f, w, conv.encode()]); continue
                    if s.startswith('{') and '"resource_url"' in s:
                        j = json.loads(s)
                        j['resource_url'] = {'oid': uri, 'skey': skey, 'data_size': int(isize), 'md5': md5}
                        j['md5'] = md5; j['cover_width'] = int(iw); j['cover_height'] = int(ih)
                        out.append([f, w, json.dumps(j, separators=(',', ':'), ensure_ascii=False).encode()]); continue
                    if re.fullmatch(r'[0-9a-fA-F-]{36}', s):
                        out.append([f, w, new_cmid.encode()]); continue
                try: sub = parse(val)
                except Exception:
                    out.append([f, w, val]); continue
                keys = [x[2] for x in sub if x[0] == 1 and x[1] == 2]
                firstkey = keys[0] if keys else b''
                if firstkey in (b's:client_message_id', b's:stime'):
                    ss = []
                    for x in sub:
                        if x[0] == 2 and x[1] == 2:
                            x = [x[0], x[1], new_cmid.encode() if firstkey == b's:client_message_id' else now_ms.encode()]
                        ss.append(x)
                    out.append([f, w, enc(ss)]); continue
                out.append([f, w, val]); continue
            elif w == 0 and f == 3:
                out.append([f, w, short]); continue
            out.append([f, w, val])
        return out

    newnested = fix_nested(nested)
    nb = enc(newnested)
    newinner = bytearray()
    for f, w, val in inner8:
        if f == 100: newinner += wv((100 << 3) | 2) + wv(len(nb)) + nb
        else: newinner += enc([[f, w, val]])
    body = bytearray()
    for f, w, val in top:
        if f == 8:
            body += wv((8 << 3) | 2) + wv(len(newinner)) + newinner
        elif f == 15:
            hf = parse(val)
            n0 = [x for x in hf if x[0] == 1 and x[1] == 2]
            name = n0[0][2].decode('utf-8', 'replace') if n0 else ''
            nf = []
            for f2, w2, v2 in hf:
                if f2 == 2 and w2 == 2:
                    if name == 'identity_security_token': v2 = json.dumps({'token': tok}).encode()
                    elif name == 'identity_security_device_id': v2 = device_id.encode()
                    elif name == 'identity_security_aid': v2 = b'6383'
                nf.append([f2, w2, v2])
            hb = enc(nf)
            body += wv((15 << 3) | 2) + wv(len(hb)) + hb
        else:
            body += enc([[f, w, val]])
    body = bytes(body)

    set_stage('guard')
    try:
        ts = int(time.time())
        r = subprocess.run(['java', '-cp', CP, 'GuardGen', ts_sign, ticket, '/v1/message/send', str(ts)], capture_output=True, text=True, timeout=120)
        cd_b64 = (r.stdout or '').strip().splitlines()[-1]
        cd = json.loads(base64.b64decode(cd_b64).decode()); cd['t_trust'] = 1
        cd_b64 = base64.b64encode(json.dumps(cd, separators=(',', ':')).encode()).decode()
        qs = 'verifyFp=' + urllib.parse.quote(s_v_web_id, safe='') + '&fp=' + urllib.parse.quote(s_v_web_id, safe='') + '&msToken=' + urllib.parse.quote(ms, safe='')
        sab = abogus(qs)
        url = 'https://imapi.douyin.com/v1/message/send?' + qs + '&a_bogus=' + urllib.parse.quote(sab, safe='')
        headers = {'Cookie': cookie_str, 'User-Agent': UA, 'Accept': 'application/x-protobuf', 'Content-Type': 'application/x-protobuf',
                   'Referer': 'https://www.douyin.com/', 'Origin': 'https://www.douyin.com',
                   'bd-ticket-guard-client-data': cd_b64, 'bd-ticket-guard-ree-public-key': pub_raw,
                   'bd-ticket-guard-version': '2', 'bd-ticket-guard-web-version': '2', 'bd-ticket-guard-web-sign-type': '1'}
        req = urllib.request.Request(url, data=body, headers=headers, method='POST')
    except Exception as error:
        fail('guard', '%s: %s' % (type(error).__name__, error))

    set_stage('send')
    POST_ATTEMPTED = True
    try:
        with urllib.request.urlopen(req, timeout=30, context=ssl.create_default_context()) as resp:
            rb = resp.read(); status = resp.status
    except urllib.error.HTTPError as error:
        rb = error.read(); status = error.code
    except Exception as error:
        emit({'success': False, 'stage': 'send', 'outcome': UNKNOWN_OUTCOME,
              'message': 'send POST failed after dispatch: %s: %s' % (type(error).__name__, str(error)[:300])})
        return
    text = rb.decode('utf-8', 'replace')
    if is_success_response(status, rb):
        emit({'success': True, 'stage': 'done', 'message': 'sent', 'image': os.path.basename(image), 'width': int(iw), 'height': int(ih), 'size': int(isize), 'md5': md5, 'resp_len': len(rb)})
        return
    emit({'success': False, 'stage': 'send', 'outcome': PRE_SEND_OUTCOME, 'message': 'send rejected: ' + text[:200], 'status': status, 'resp_hex': rb[:48].hex()})


if __name__ == '__main__':
    try:
        main()
    except SystemExit:
        raise
    except BaseException as error:
        outcome = UNKNOWN_OUTCOME if POST_ATTEMPTED else PRE_SEND_OUTCOME
        try:
            emit({'success': False, 'stage': STAGE, 'outcome': outcome,
                  'message': 'uncaught %s: %s' % (type(error).__name__, str(error)[:300])})
        finally:
            traceback.print_exc()
        sys.exit(1)
