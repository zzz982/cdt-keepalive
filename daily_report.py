#!/usr/bin/env python3
"""阿里云日报：CDT流量 / 账户余额 / 昨日账单 / ECS实例状态。纯标准库。"""
import argparse, base64, datetime, hashlib, hmac, json, os, sys
import urllib.parse, urllib.request, uuid

AK = ''
SK = ''
TG_TOKEN = ''
TG_CHAT = ''
INSTANCE_ID = 'i-6we4s32x1wl4wip6lggk'
REGION = 'ap-northeast-1'
FREE_GB = 200
KEEPALIVE_GB = 180
WARN_GB = 170


def pct(s):
    return urllib.parse.quote(str(s), safe='')


def api(host, version, params):
    p = dict(params)
    p.update(Action=p.pop('Action'), Version=version, Format='JSON', AccessKeyId=AK, SignatureMethod='HMAC-SHA1', SignatureVersion='1.0', Timestamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), SignatureNonce=str(uuid.uuid4()))
    qs = '&'.join(f"{pct(k)}={pct(p[k])}" for k in sorted(p))
    sts = 'GET&%2F&' + pct(qs)
    sig = base64.b64encode(hmac.new((SK + '&').encode(), sts.encode(), hashlib.sha1).digest()).decode()
    url = f"https://{host}/?Signature={pct(sig)}&{qs}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def clean_amount(v):
    if v is None:
        return None
    s = str(v).replace(',', '').strip()
    try:
        return float(s)
    except ValueError:
        return None


def fmt_amount(v):
    n = clean_amount(v)
    return f"{n:.2f}" if n is not None else str(v)


def find_values(obj, key):
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                out.append(v)
            out.extend(find_values(v, key))
    elif isinstance(obj, list):
        for i in obj:
            out.extend(find_values(i, key))
    return out


def section_cdt():
    lines = ['【CDT 流量】']
    data = api('cdt.aliyuncs.com', '2021-08-13', {'Action': 'ListCdtInternetTraffic'})
    total = 0.0
    count = 0
    for v in find_values(data, 'Traffic'):
        n = clean_amount(v)
        if n is not None:
            total += n
            count += 1
    gb = total / (1024 ** 3)
    lines.append(f'已用流量: {gb:.2f} GB (Traffic 明细 {count} 条)')
    lines.append(f'免费额度: {FREE_GB} GB，保活阈值: {KEEPALIVE_GB} GB')
    if gb >= WARN_GB:
        lines.append(f'⚠️ CDT流量已达 {gb:.2f} GB (>= {WARN_GB} GB 警告线)')
    if gb < KEEPALIVE_GB:
        lines.append(f'⚠️ 未达保活阈值，还差 {KEEPALIVE_GB - gb:.2f} GB')
    elif gb < FREE_GB:
        lines.append('✅ 已达保活阈值，仍在免费额度内')
    else:
        lines.append(f'⚠️ 已超免费额度 {gb - FREE_GB:.2f} GB')
    return '\n'.join(lines)


def section_balance():
    lines = ['【账户余额】']
    data = api('business.ap-southeast-1.aliyuncs.com', '2017-12-14', {'Action': 'QueryAccountBalance'})
    body = data.get('Data') or data
    if not isinstance(body, dict):
        raise RuntimeError(str(data)[:300])
    shown = False
    for key in ('AvailableAmount', 'AvailableBalance', 'AvailableCashAmount', 'CreditBalance', 'AvailableCreditAmount', 'Balance', 'CashAmount'):
        if key in body and body[key] not in (None, ''):
            lines.append(f'{key}: {fmt_amount(body[key])}')
            shown = True
            if key == 'AvailableAmount':
                break
    if not shown:
        for k, v in body.items():
            if any(s in k for s in ('Balance', 'Amount', 'Cash', 'Credit')):
                lines.append(f'{k}: {fmt_amount(v)}')
                shown = True
    if not shown:
        lines.append(f'原始返回: {str(body)[:300]}')
    return '\n'.join(lines)


def section_bill():
    lines = ['【昨日费用】']
    yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    billing_cycle = yesterday[:7]
    data = api('business.ap-southeast-1.aliyuncs.com', '2017-12-14', {'Action': 'QueryBill', 'BillingCycle': billing_cycle, 'BillingDate': yesterday, 'Granularity': 'DAILY', 'IsGroupByService': 'false'})
    items = []
    body = data.get('Data') or {}
    if isinstance(body, dict):
        items = ((body.get('Items') or {}).get('Item') or body.get('Item') or [])
    if not isinstance(items, list):
        items = [items] if items else []
    total_yesterday = 0.0
    total_all = 0.0
    matched = 0
    for it in items:
        if not isinstance(it, dict):
            continue
        amt = clean_amount(it.get('PretaxAmount', it.get('Amount', it.get('PretaxGrossAmount'))))
        if amt is None:
            continue
        total_all += amt
        date_val = str(it.get('BillDate') or it.get('BillingDate') or it.get('Date') or it.get('UsageStartTime') or '')[:10]
        if date_val == yesterday:
            total_yesterday += amt
            matched += 1
    lines.append(f'日期: {yesterday}')
    if matched:
        lines.append(f'昨日费用 (PretaxAmount 合计): {total_yesterday:.2f}')
    elif items:
        lines.append(f'昨日费用: 未按日期匹配到明细，账单周期合计: {total_all:.2f}')
    else:
        lines.append('昨日费用: 暂无账单明细')
    return '\n'.join(lines)


def section_instance():
    lines = ['【ECS 实例】']
    data = api(f'ecs.{REGION}.aliyuncs.com', '2014-05-26', {'Action': 'DescribeInstances', 'RegionId': REGION, 'InstanceIds': json.dumps([INSTANCE_ID])})
    insts = (((data.get('Instances') or {}).get('Instance')) or [])
    if not insts:
        lines.append(f'未找到实例 {INSTANCE_ID}: {str(data)[:300]}')
        return '\n'.join(lines)
    inst = insts[0] if isinstance(insts, list) else insts
    lines.append(f"实例: {inst.get('InstanceName') or '-'} ({INSTANCE_ID})")
    lines.append(f"状态: {inst.get('Status') or '-'}")
    lines.append(f"到期时间: {inst.get('ExpiredTime') or '-'}")
    lines.append(f"创建时间: {inst.get('CreationTime') or '-'}")
    lines.append(f"公网带宽: {inst.get('InternetMaxBandwidthOut') or '-'} Mbps")
    lines.append(f"付费类型: {inst.get('InstanceChargeType') or '-'}")
    return '\n'.join(lines)


def build_report():
    today = datetime.date.today().isoformat()
    parts = [f'阿里云日报 {today}']
    for name, fn in [('CDT 流量', section_cdt), ('账户余额', section_balance), ('昨日费用', section_bill), ('ECS 实例', section_instance)]:
        try:
            parts.append(fn())
        except Exception as e:
            parts.append(f'【{name}】\n获取失败: {e}')
    return '\n\n'.join(parts)


def send_telegram(text):
    if not TG_TOKEN or not TG_CHAT:
        print('未配置 TG_BOT_TOKEN/TG_CHAT_ID，跳过发送', file=sys.stderr)
        return False
    body = json.dumps({'chat_id': TG_CHAT, 'text': text}).encode()
    req = urllib.request.Request(f'https://api.telegram.org/bot{TG_TOKEN}/sendMessage', data=body, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = json.load(r)
    print(f"Telegram 发送结果: ok={resp.get('ok')}")
    return bool(resp.get('ok'))


def main():
    global AK, SK, TG_TOKEN, TG_CHAT
    AK = os.environ.get('ALIYUN_ACCESS_KEY_ID', '')
    SK = os.environ.get('ALIYUN_ACCESS_KEY_SECRET', '')
    TG_TOKEN = os.environ.get('TG_BOT_TOKEN', '')
    TG_CHAT = os.environ.get('TG_CHAT_ID', '')
    ap = argparse.ArgumentParser(description='阿里云日报')
    ap.add_argument('--dry-run', action='store_true', help='只打印不发送')
    ap.add_argument('--test', action='store_true', help='带 [TEST] 前缀发送 Telegram')
    args = ap.parse_args()
    if not AK or not SK:
        print('未配置 ALIYUN_ACCESS_KEY_ID/ALIYUN_ACCESS_KEY_SECRET', file=sys.stderr)
    report = build_report()
    if args.test:
        report = '[TEST] ' + report
    print(report)
    if args.dry_run:
        print('\n[dry-run] 未发送 Telegram')
        return 0
    send_telegram(report)
    return 0


if __name__ == '__main__':
    sys.exit(main())
