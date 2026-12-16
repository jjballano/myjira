# Rutas públicas de Coolify (coolify-public-routes)

Servicio de la VM `coolify-local` que compila `/data/coolify/proxy/public-routes/routes.yml` para Traefik a partir de los metadatos de Coolify y de los contenedores en marcha. Sirve a todas las apps de `*.jjballano.com`, no solo a MyJira. No se despliega con MyJira: estos ficheros son la fuente de lo instalado en la VM.

| Fichero | En la VM |
| --- | --- |
| `sync-proxy.py` | `/usr/local/lib/coolify-public-routes/sync-proxy.py` |
| `export-proxy-resources.php` | `/usr/local/lib/coolify-public-routes/export-proxy-resources.php` |
| `coolify-public-routes.service` | `/etc/systemd/system/coolify-public-routes.service` |

Comportamiento ante fallos:

- Si un contenedor está en mal estado (por ejemplo, reiniciándose sin IP), pierde su ruta solo ese contenedor; las demás apps la conservan.
- Si fallan los metadatos de Coolify o la inspección del proxy, se retiran todas las rutas: no se mantiene una ruta que podría apuntar a una IP reasignada (`test-route-failure.py`).

Pruebas sin red: `python3 deploy/test-sync-proxy.py`.

Instalación (copia de seguridad antes, reinicia solo este servicio):

```sh
stamp=$(date -u +%Y%m%dT%H%M%SZ)
orb -m coolify-local sudo cp -a /usr/local/lib/coolify-public-routes/sync-proxy.py /usr/local/lib/coolify-public-routes/sync-proxy.py.bak-$stamp
orb -m coolify-local sudo install -o root -g root -m 755 /dev/stdin /usr/local/lib/coolify-public-routes/sync-proxy.py < deploy/sync-proxy.py
orb -m coolify-local sudo systemctl restart coolify-public-routes
```
