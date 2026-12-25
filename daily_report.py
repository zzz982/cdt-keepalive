#!/usr/bin/env python3
"""Aliyun daily report -> Telegram. Read-only APIs, stdlib only.
Signing style aligned with zzz982/cdt-keepalive keepalive.py.
Env: ALIYUN_ACCESS_KEY_ID, ALIYUN_ACCESS_KEY_SECRET, TG_BOT_TOKEN, TG_CHAT_ID
Flags: --dry-run (print only, includes bill comparison), --test ([TEST] prefix)
BSS endpoint: business.ap-southeast-1.aliyuncs.com (international site, verified 2026-12-25)
"""
import os, sys, json, urllib.request, urllib.parse, urllib.error
import hmac, hashlib, base64, uuid, datetime

REGION = 'ap-northeast-1'
INSTANCE = os.environ.get('ECS_INSTANCE_ID','').strip()
if not INSTANCE: raise SystemExit('ERROR: ECS_INSTANCE_ID not set')
FREE_GB, KEEPALIVE_GB = 200, 180
DRY = '--dry-run' in sys.argv
TEST = '--test' in sys.argv
AK = SK = None

def money(v):
    return float(str(v).replace(',', ''))

def call(host, version, action, params=None):
    p = dict(params or {})
    p.update(Action=action, Format='JSON', Version=version, AccessKeyId=AK,
             SignatureMethod='HMAC-SHA1',
             Timestamp=datetime.datetime.now(datetime.timezone.utc)
             .strftime('%Y-%m-%dT%H:%M:%SZ'),
             SignatureVersion='1.0', SignatureNonce=str(uuid.uuid4()))
    qs = urllib.parse.urlencode(sorted(p.items()), quote_via=urllib.parse.quote)
    sts = 'GET&%2F&' + urllib.parse.quote(qs, safe='')
    sig = base64.b64encode(
        hmac.new((SK + '&').encode(), sts.encode(), hashlib.sha1).digest()
    ).decode()
    url = f"https://{host}/?{qs}&Signature={urllib.parse.quote(sig, safe='')}"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        print(f'HTTPError {e.code} action={action}')
        raise

def main():
    global AK, SK
    AK = os.environ.get('ALIYUN_ACCESS_KEY_ID')
    SK = os.environ.get('ALIYUN_ACCESS_KEY_SECRET')
    if not AK or not SK:
        sys.exit('ERROR: ALIYUN_ACCESS_KEY_ID / ALIYUN_ACCESS_KEY_SECRET not set')
    tz = datetime.timezone(datetime.timedelta(hours=8))
    now = datetime.datetime.now(tz)
    yesterday = (now.date() - datetime.timedelta(days=1)).isoformat()
    lines = [f"📊 阿里云日报 {now.date()} (数据截至上海时间 {now:%H:%M})"]
    warn = False
    try:
        d = call('cdt.aliyuncs.com', '2021-08-13', 'ListCdtInternetTraffic')
        gb = sum(i.get('Traffic', 0) for i in d.get('TrafficDetails', [])) / 1024**3
        lines.append(f"🌐 CDT已用 {gb:.2f}GB / 免费{FREE_GB}GB, 距保活线{KEEPALIVE_GB}GB还剩 {KEEPALIVE_GB - gb:.2f}GB")
        if gb >= 170: warn = True
    except Exception as e:
        lines.append(f"🌐 CDT流量: 查询失败 ({type(e).__name__})"); warn = True
    currency = ''
    try:
        bal = call('business.ap-southeast-1.aliyuncs.com', '2017-12-14', 'QueryAccountBalance')
        data = bal.get('Data', {})
        avail = money(data.get('AvailableAmount', 0))
        currency = data.get('Currency', '')
        lines.append(f"💰 账户余额: {avail:.2f} {currency}")
        if avail < 0: warn = True  # pay-as-you-go card, 0 balance is normal
    except Exception as e:
        lines.append(f"💰 账户余额: 查询失败 ({type(e).__name__})"); warn = True
    try:
        daily = call('business.ap-southeast-1.aliyuncs.com', '2017-12-14', 'QueryBill',
                     {'BillingCycle': yesterday[:7], 'BillingDate': yesterday,
                      'Granularity': 'DAILY', 'IsHideZeroCharge': 'true'})
        items = daily.get('Data', {}).get('Items', {}).get('Item', [])
        bill_currency = next((i.get('Currency') for i in items if i.get('Currency')), currency)
        total = sum(money(i.get('PretaxAmount', 0)) for i in items)
        lines.append(f"🧾 昨日({yesterday})费用合计: {total:.2f} {bill_currency}")
        for i in items:
            lines.append(f"  - {i.get('ProductName')}: {money(i.get('PretaxAmount', 0)):.2f} {i.get('Currency', bill_currency)}")
        if DRY:
            mon = call('business.ap-southeast-1.aliyuncs.com', '2017-12-14',
                       'QueryBillOverview', {'BillingCycle': yesterday[:7]})
            print('bill items:', len(items))
    except Exception as e:
        lines.append(f"🧾 昨日费用: 查询失败 ({type(e).__name__})"); warn = True
    try:
        s = call(f'ecs.{REGION}.aliyuncs.com', '2014-05-26', 'DescribeInstances',
                 {'RegionId': REGION, 'InstanceIds': json.dumps([INSTANCE])})
        insts = s.get('Instances', {}).get('Instance', [])
        if not insts:
            lines.append("🖥 东京实例: 查询失败 (实例列表为空)"); warn = True
        else:
            lines.append(f"🖥 东京实例: {insts[0]['Status']}")
            if insts[0]['Status'] != 'Running': warn = True
    except Exception as e:
        lines.append(f"🖥 东京实例: 查询失败 ({type(e).__name__})"); warn = True
    if warn: lines[0] = '⚠️ ' + lines[0]
    if TEST: lines[0] = '[TEST] ' + lines[0]
    text = '\n'.join(lines)
    if os.environ.get('REPORT_PRINT')=='1': print(text)
    else: print('report built, warn=', warn)
    if DRY: return
    token = os.environ.get('TG_BOT_TOKEN')
    chat_id = os.environ.get('TG_CHAT_ID')
    if not token or not chat_id:
        sys.exit('ERROR: TG_BOT_TOKEN / TG_CHAT_ID not set')
    body = json.dumps({'chat_id': chat_id, 'text': text}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage",
        data=body, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as r:
        print('telegram ok:', json.load(r).get('ok'))

if __name__ == '__main__':
    main()
