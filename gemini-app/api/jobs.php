<?php
require __DIR__ . '/common.php';
auth();
$a = action(); $b = body();
function jpath($id) { if (!preg_match('/^[a-z0-9]{4,40}$/i', (string)$id)) out(['error' => 'Bad job id'], 400); return DATA . '/jobs/' . $id . '.php'; }
function meta($j) {
  $t = $j['track'] ?? [];
  $thumb = (string)($j['thumb'] ?? ''); if (strlen($thumb) > 60000 || strpos($thumb, 'data:image/') !== 0) $thumb = '';
  return ['id' => $j['id'], 'business' => $j['client']['business'] ?? '', 'contact' => $j['client']['contact'] ?? '', 'address' => $j['client']['address'] ?? '',
    'date' => $j['date'] ?? '', 'updated' => $j['updated'] ?? 0, 'total' => (float)($j['sum']['total'] ?? 0),
    'status' => $t['status'] ?? 'new', 'sentAt' => $t['sentAt'] ?? '', 'spokeAt' => $t['spokeAt'] ?? '', 'lastNote' => $t['log'][0]['note'] ?? '', 'thumb' => $thumb];
}
function save_job($j) {
  if (!write_store(jpath($j['id'] ?? ''), $j)) out(['error' => 'Could not save on the server (disk full?)'], 500);
  write_store(DATA . '/jobs/' . $j['id'] . '.meta.php', meta($j));
}
if ($a === 'list') {
  $list = [];
  foreach (glob(DATA . '/jobs/*.meta.php') ?: [] as $f) {
    $m = read_store($f); if (!$m) continue;
    if (!array_key_exists('status', $m)) { $j = read_store(substr($f, 0, -9) . '.php'); if ($j) { $m = meta($j); write_store($f, $m); } }
    $list[] = $m;
  }
  usort($list, fn($x, $y) => ($y['updated'] ?? 0) <=> ($x['updated'] ?? 0));
  out(['jobs' => $list]);
}
if ($a === 'get') { $j = read_store(jpath($_GET['id'] ?? '')); if (!$j) out(['error' => 'Job not found'], 404); out(['job' => $j]); }
if ($a === 'save') { $j = $b['job'] ?? null; if (!is_array($j)) out(['error' => 'Bad data'], 400); jpath($j['id'] ?? ''); save_job($j); out(['ok' => true]); }
if ($a === 'status') {
  $j = read_store(jpath($b['id'] ?? '')); if (!$j) out(['error' => 'Job not found'], 404);
  $st = (string)($b['status'] ?? ''); if (!in_array($st, ['new', 'sent', 'talked', 'won', 'lost'], true)) out(['error' => 'Bad status'], 400);
  $t = $j['track'] ?? ['status' => 'new', 'log' => []]; $t['status'] = $st; $today = (string)($b['today'] ?? date('Y-m-d'));
  if ($st === 'sent' && empty($t['sentAt'])) { $t['sentAt'] = $today; array_unshift($t['log'], ['d' => $today, 'type' => 'sent', 'note' => '']); }
  if ($st === 'talked' && empty($t['spokeAt'])) { $t['spokeAt'] = $today; array_unshift($t['log'], ['d' => $today, 'type' => 'talked', 'note' => '']); }
  $j['track'] = $t; save_job($j); out(['ok' => true, 'track' => $t]);
}
if ($a === 'delete') { $p = jpath($b['id'] ?? ''); @unlink($p); @unlink(substr($p, 0, -4) . '.meta.php'); out(['ok' => true]); }
out(['error' => 'Unknown action'], 400);
