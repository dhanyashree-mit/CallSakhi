import dns.resolver

try:
    domain = 'cluster0.agdir.mongodb.net'
    results = dns.resolver.resolve('_mongodb._tcp.' + domain, 'SRV')
    for result in results:
        print(f'{result.target}:{result.port}')
except Exception as e:
    print(f'Error: {e}')
