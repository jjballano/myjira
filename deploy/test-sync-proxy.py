#!/usr/bin/env python3
"""Offline checks of sync-proxy.py: one broken container never removes the other apps' routes."""
import importlib.util
import pathlib
import subprocess
import unittest

spec = importlib.util.spec_from_file_location('sync_proxy', pathlib.Path(__file__).with_name('sync-proxy.py'))
sp = importlib.util.module_from_spec(spec); spec.loader.exec_module(sp)


def resource(uuid, host):
    return {'uuid': uuid, 'kind': 'application', 'fqdn': f'https://{host}', 'port': 8000, 'network': 'coolify'}


def container(uuid, ip='10.0.1.5', running=True):
    return {'Name': '/' + uuid, 'Config': {'Labels': {'coolify.managed': 'true', 'coolify.type': 'application',
                                                       'coolify.applicationUuid': uuid}},
            'HostConfig': {'NetworkMode': 'bridge', 'Privileged': False}, 'State': {'Running': running},
            'NetworkSettings': {'Networks': {'coolify': {'IPAddress': ip}}}}


class Isolation(unittest.TestCase):
    def hosts(self, config):
        return sorted(r['rule'] for r in config['http']['routers'].values())

    def test_restarting_container_without_ip_drops_only_its_own_route(self):
        # Incident 2026-12-16: Brain in an OOM restart loop had IPAddress '' -> ValueError -> 0 routes for all.
        config = sp.compile_routes([resource('reads1', 'reads.jjballano.com'), resource('brain1', 'brain.jjballano.com')],
                                   [container('reads1'), container('brain1', ip='')], {'coolify'})
        self.assertEqual(self.hosts(config), ['Host(`reads.jjballano.com`)'])

    def test_malformed_container_record_is_skipped(self):
        broken = container('brain1'); del broken['HostConfig']
        config = sp.compile_routes([resource('reads1', 'reads.jjballano.com'), resource('brain1', 'brain.jjballano.com')],
                                   [broken, container('reads1', ip='10.0.1.6')], {'coolify'})
        self.assertEqual(self.hosts(config), ['Host(`reads.jjballano.com`)'])

    def test_healthy_containers_all_routed_and_public_or_ipv6_addresses_refused(self):
        config = sp.compile_routes([resource('a1', 'a.jjballano.com'), resource('b1', 'b.jjballano.com'),
                                    resource('c1', 'c.jjballano.com')],
                                   [container('a1'), container('b1', ip='8.8.8.8'), container('c1', ip='fd00::5')],
                                   {'coolify'})
        self.assertEqual(self.hosts(config), ['Host(`a.jjballano.com`)'])

    def test_vanished_container_between_ps_and_inspect_is_skipped(self):
        calls = []
        def command(args, **kwargs):
            calls.append(args)
            if args[:3] == ['docker', 'exec', '-i']:
                return b'[{"uuid":"a1","kind":"application","fqdn":"https://a.jjballano.com","port":8000,"network":"coolify"}]'
            if args[:2] == ['docker', 'ps']: return b'gone\nalive\n'
            if args[-1] == 'gone': raise subprocess.CalledProcessError(1, args)
            if args[-1] == 'alive':
                import json; return json.dumps(container('a1')).encode()
            if args[-1] == 'coolify-proxy': return b'{"coolify": {}}'
            raise AssertionError(args)
        published = []
        original = sp.command, sp.publish, sp.EXPORTER
        sp.command, sp.publish = command, published.append
        sp.EXPORTER = pathlib.Path(__file__)
        try:
            sp.sync()
        finally:
            sp.command, sp.publish, sp.EXPORTER = original
        self.assertEqual(self.hosts(published[0]), ['Host(`a.jjballano.com`)'])


if __name__ == '__main__':
    unittest.main()
