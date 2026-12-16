<?php
// Read only the routing metadata needed by the host synchronizer, never secrets.
require '/var/www/html/vendor/autoload.php';
$app = require '/var/www/html/bootstrap/app.php';
$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();
$result = [];
foreach (App\Models\ServiceApplication::with('service')->get() as $part) {
    $service = $part->service;
    if (!$service || $service->server_id !== 0 || !$part->fqdn || $service->is_maintenance_enabled) continue;
    $result[] = [
        'kind' => 'service', 'uuid' => $part->uuid, 'parent' => $service->uuid,
        'fqdn' => $part->fqdn, 'overrides' => $part->domain_port_overrides ?? [],
        'port' => $part->getRequiredPort(), 'network' => $service->uuid,
    ];
}
foreach (App\Models\Application::with('destination')->get() as $resource) {
    if (!$resource->destination || $resource->destination->server_id !== 0 || !$resource->fqdn) continue;
    if ($resource->is_http_basic_auth_enabled || $resource->is_maintenance_enabled) continue;
    // Git Compose has per-service metadata; use a Compose Service for this workflow.
    if ($resource->build_pack === 'dockercompose') continue;
    $result[] = [
        'kind' => 'application', 'uuid' => $resource->uuid, 'parent' => $resource->uuid,
        'fqdn' => $resource->fqdn, 'overrides' => $resource->domain_port_overrides ?? [],
        'port' => explode(',', (string)$resource->ports_exposes)[0],
        'network' => $resource->destination->network,
    ];
}
echo json_encode($result, JSON_THROW_ON_ERROR);
