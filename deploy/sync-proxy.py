#!/usr/bin/env python3
"""Compile a minimal public route table from Coolify metadata and live containers."""
import hashlib
import ipaddress
import json
import os
import pathlib
import re
import subprocess
import sys
import time
from urllib.parse import urlsplit

DIRECTORY = pathlib.Path('/data/coolify/proxy/public-routes')
EXPORTER = pathlib.Path('/usr/local/lib/coolify-public-routes/export-proxy-resources.php')
RESERVED = set('cloud coolify panel admin dashboard proxy traefik api mail email smtp smtps imap imaps pop pop3 pop3s webmail autodiscover autoconfig mta-sts submission sieve exchange outlook calendar contacts cpanel cpcalendars cpcontacts mx mx1 mx2 ns ns1 ns2 dns ftp sftp ssh vpn ha hass hassio home homeassistant home-assistant'.split())
MYJIRA = 'ctolwzayftr26m83us9wzioi'


def command(args, **kwargs):
    return subprocess.check_output(args, timeout=12, **kwargs)


def allowed(host):
    match = re.fullmatch(r'([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)\.jjballano\.com', host)
    return bool(match and match[1] not in RESERVED and not re.match(r'^(?:mail|smtp|imap|pop|mx|ns|autodiscover|autoconfig)', match[1]))


def publish(config):
    DIRECTORY.mkdir(mode=0o755, parents=True, exist_ok=True)
    target = DIRECTORY / 'routes.yml'  # JSON is a YAML subset accepted by Traefik.
    count = len(config['http']['routers'])
    if not count:
        # Traefik's YAML decoder rejects empty router/service maps and keeps the
        # previous config. An unattached middleware is valid and removes routes.
        config = {'http': {'middlewares': {'no-public-routes': {'headers': {'customResponseHeaders': {'X-No-Public-Routes': '1'}}}}}}
    data = json.dumps(config, sort_keys=True, separators=(',', ':')) + '\n'
    if target.exists() and target.read_text() == data:
        return
    temp = DIRECTORY / 'routes.tmp'
    temp.write_text(data)
    temp.chmod(0o644)
    os.replace(temp, target)
    print('Public routes updated: ' + str(count), flush=True)


def backend(resource, container, proxy_networks):
    """The private IPv4 address of a running container owned by this resource, or None."""
    labels = container['Config'].get('Labels') or {}
    if labels.get('coolify.managed') != 'true' or labels.get('coolify.type') != resource['kind'] or labels.get('coolify.pullRequestId', '0') != '0':
        return None
    if resource['kind'] == 'service':
        owns = labels.get('coolify.serviceUuid') == resource['parent'] and labels.get('coolify.service.subUuid') == resource['uuid'] and labels.get('coolify.service.subType') == 'application'
    else:
        owns = labels.get('coolify.applicationUuid') == resource['uuid']
    if not owns or container['Name'].lstrip('/').startswith('coolify') or container['HostConfig']['NetworkMode'] == 'host' or container['HostConfig']['Privileged']:
        return None
    # Do not silently drop security middleware configured in Coolify/Compose.
    if any(re.search(r'\.(?:basicauth|digestauth|forwardauth|ipallowlist|ipwhitelist|plugin)\.', key.lower()) for key in labels):
        return None
    if not container['State']['Running']:
        return None
    network = resource['network']
    endpoint = container['NetworkSettings']['Networks'].get(network)
    if not endpoint:
        return None
    address = ipaddress.ip_address(endpoint['IPAddress'])
    if address.version != 4 or not address.is_private or address.is_loopback or address.is_link_local:
        return None
    if network not in proxy_networks:
        command(['docker', 'network', 'connect', network, 'coolify-proxy'], stderr=subprocess.DEVNULL)
        proxy_networks.add(network)
    return address


def compile_routes(resources, containers, proxy_networks):
    routes = {}
    for resource in resources:
        if not re.fullmatch(r'[a-z0-9]+', resource['uuid']):
            continue
        for raw in resource['fqdn'].split(','):
            try:
                url = urlsplit(raw.strip())
                host = (url.hostname or '').lower()
                if url.scheme not in ('http', 'https') or url.username or url.password or url.path not in ('', '/') or url.query or url.fragment or not allowed(host):
                    continue
                if host == 'myjira.jjballano.com' and resource['uuid'] != MYJIRA:
                    continue
                canonical = url.scheme + '://' + host
                overrides = resource.get('overrides') or {}
                port = int(url.port or overrides.get(canonical) or overrides.get(canonical + '/') or resource.get('port') or 0)
                if not 1 <= port <= 65535:
                    continue
            except (ValueError, TypeError):
                continue
            for container in containers:
                try:
                    server = backend(resource, container, proxy_networks)
                except (ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
                    # One container in a bad state (e.g. restarting with no IP yet) must not take every
                    # other app's route down: skip only it (incident 2026-12-16, Brain OOM loop).
                    continue
                if server is not None:
                    routes.setdefault(host, {}).setdefault(resource['uuid'], set()).add(f'http://{server}:{port}')
    config = {'http': {'routers': {}, 'services': {}}}
    for host, owners in sorted(routes.items()):
        # A conflicting domain assignment must not choose an arbitrary owner.
        if len(owners) != 1:
            continue
        key = 'app-' + hashlib.sha256(host.encode()).hexdigest()[:20]
        config['http']['routers'][key] = {'entryPoints': ['http'], 'rule': f'Host(`{host}`)', 'service': key}
        config['http']['services'][key] = {'loadBalancer': {'servers': [{'url': server} for server in sorted(next(iter(owners.values())))]}}
    return config


def sync():
    resources = json.loads(command(['docker', 'exec', '-i', 'coolify', 'php'], input=EXPORTER.read_bytes()))
    ids = command(['docker', 'ps', '-q', '--filter', 'label=coolify.managed=true']).decode().split()
    # Inspect only selected fields; Docker environment values never leave Docker.
    template = '{"Id":{{json .Id}},"Name":{{json .Name}},"Config":{"Labels":{{json .Config.Labels}}},"HostConfig":{"NetworkMode":{{json .HostConfig.NetworkMode}},"Privileged":{{json .HostConfig.Privileged}}},"State":{"Running":{{json .State.Running}}},"NetworkSettings":{"Networks":{{json .NetworkSettings.Networks}}}}'
    containers = []
    for item in ids:
        try:
            containers.append(json.loads(command(['docker', 'inspect', '--format', template, item])))
        except (subprocess.SubprocessError, ValueError):
            continue   # removed or restarting between `docker ps` and `inspect`: only it loses its route
    proxy = json.loads(command(['docker', 'inspect', '--format', '{{json .NetworkSettings.Networks}}', 'coolify-proxy']))
    publish(compile_routes(resources, containers, set(proxy)))


if __name__ == '__main__':
    while True:
        try:
            sync()
        except Exception as error:
            # Never keep a stale route after a metadata or Docker error.
            publish({'http': {'routers': {}, 'services': {}}})
            print('Routing unavailable: ' + type(error).__name__, flush=True)
            if '--once' in sys.argv:
                raise SystemExit(1)
        if '--once' in sys.argv:
            break
        time.sleep(3)
