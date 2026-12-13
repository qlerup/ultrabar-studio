"""Declarative desktop data sources. No executable package code."""
import re
from urllib.parse import urlsplit


def validate(source, fields):
    def require(ok):
        if not ok:
            raise ValueError('Invalid desktop live source.')

    def path(value):
        return isinstance(value, str) and re.fullmatch(r'[A-Za-z_]\w{0,47}(?:\.[A-Za-z_]\w{0,47}){0,6}', value, re.ASCII)

    require(isinstance(source, dict) and set(source) == {
        'clientId','deviceUrl','tokenUrl','verifyUrl','manageUrl','queryUrl','query',
        'account','collection','name','metrics','sum','selection','sort','active','labels','pageSize'})
    require(re.fullmatch(r'[a-zA-Z0-9._-]{1,128}', str(source['clientId'])) and isinstance(source['clientId'], str))
    host = None
    for key in ('deviceUrl','tokenUrl','verifyUrl','manageUrl','queryUrl'):
        url = source[key]
        require(isinstance(url, str) and re.fullmatch(r'https://[a-z0-9.-]+\.[a-z]{2,20}/[a-zA-Z0-9_./-]{1,300}', url))
        domain = urlsplit(url).hostname
        host = host or domain
        require(domain == host or (key == 'queryUrl' and domain == 'api.' + host))
    query = source['query']
    require(isinstance(query,str) and len(query)<=4096 and re.match(r'^query\b',query)
            and not re.search(r'\b(mutation|subscription)\b',query))
    require(all(path(source[k]) for k in ('account','collection','name')))
    metrics = source['metrics']
    require(isinstance(metrics,dict) and 1 <= len(metrics) <= 12)
    reserved = {'ready','name','login','rows','count','page','total','error','constructor','prototype'}
    for key, value in metrics.items():
        require(re.fullmatch('[a-z][A-Za-z0-9]{0,30}',key) and key not in reserved and isinstance(value,str) and path(value.replace('.0.', '.first.')))
    require(isinstance(source['sum'],list) and 1<=len(source['sum'])<=12
            and all(isinstance(k,str) and k in metrics for k in source['sum']))
    require(type(source['pageSize']) is int and 1<=source['pageSize']<=10)
    labels = source['labels']
    require(isinstance(labels, dict) and set(labels)=={'account','connect','switch','disconnect','all','manage','refresh'})
    require(all(isinstance(x,str) and x.isprintable() and 1<=len(x)<=80 for x in labels.values()))
    for role, kind in [('selection','string'),('sort','choice'),('active','boolean')]:
        require(any(f.get('key')==source[role] and f.get('type')==kind for f in fields))

