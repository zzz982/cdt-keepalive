import os, json, urllib.request, urllib.parse, urllib.error, hmac, hashlib, base64, uuid, datetime
AK=os.environ['ALIYUN_ACCESS_KEY_ID']; SK=os.environ['ALIYUN_ACCESS_KEY_SECRET']
REGION='ap-northeast-1'; INSTANCE='i-6we4s32x1wl4wip6lggk'; LIMIT_GB=180
def call(host, action, params):
    p=dict(params); p.update(Action=action,Format='JSON',Version='2020-04-01' if 'cdt' in host else '2014-05-26',AccessKeyId=AK,SignatureMethod='HMAC-SHA1',Timestamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),SignatureVersion='1.0',SignatureNonce=str(uuid.uuid4()))
    qs=urllib.parse.urlencode(sorted(p.items()),quote_via=urllib.parse.quote)
    sts='GET&%2F&'+urllib.parse.quote(qs,safe='')
    sig=base64.b64encode(hmac.new((SK+'&').encode(),sts.encode(),hashlib.sha1).digest()).decode()
    url=f"https://{host}/?{qs}&Signature={urllib.parse.quote(sig,safe='')}"
    try:
        with urllib.request.urlopen(url,timeout=30) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        print('HTTPError',e.code,e.read().decode()); raise
d=call('cdt.aliyuncs.com','ListCdtInternetTraffic',{})
print('CDT:',json.dumps(d)[:1000])
total=sum(i.get('Traffic',0) for i in d.get('TrafficDetails',[]))
gb=total/1024**3; print(f'Traffic GB: {gb:.2f}')
s=call(f'ecs.{REGION}.aliyuncs.com','DescribeInstances',{'RegionId':REGION,'InstanceIds':json.dumps([INSTANCE])})
inst=s['Instances']['Instance'][0]; print('Status:',inst['Status'])
if gb>=LIMIT_GB and inst['Status']=='Running':
    print(call(f'ecs.{REGION}.aliyuncs.com','StopInstance',{'RegionId':REGION,'InstanceId':INSTANCE}))
elif gb<LIMIT_GB and inst['Status']=='Stopped':
    print(call(f'ecs.{REGION}.aliyuncs.com','StartInstance',{'RegionId':REGION,'InstanceId':INSTANCE}))
