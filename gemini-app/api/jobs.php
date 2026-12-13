<?php
require __DIR__ . '/common.php';
auth();
$a = action(); $b = body();
function jpath($id) { if (!preg_match('/^[a-z0-9]{4,40}$/i', (string)$id)) out(['error' => 'Bad job id'], 400); return DATA . '/jobs/' . $id . '.php'; }
if ($a === 'list') {
  $list = [];
  foreach (glob(DATA . '/jobs/*.meta.php') ?: [] as $f) { $m = read_store($f); if ($m) $list[] = $m; }
  usort($list, fn($x, $y) => ($y['updated'] ?? 0) <=> ($x['updated'] ?? 0));
  out(['jobs' => $list]);
}
if ($a === 'get') { $j = read_store(jpath($_GET['id'] ?? '')); if (!$j) out(['error' => 'Job not found'], 404); out(['job' => $j]); }
if ($a === 'save') {
  $j = $b['job'] ?? null; if (!is_array($j)) out(['error' => 'Bad data'], 400);
  $p = jpath($j['id'] ?? '');
  if (!write_store($p, $j)) out(['error' => 'Could not save on the server (disk full?)'], 500);
  write_store(DATA . '/jobs/' . $j['id'] . '.meta.php', ['id' => $j['id'], 'business' => $j['client']['business'] ?? '', 'date' => $j['date'] ?? '', 'updated' => $j['updated'] ?? time()]);
  out(['ok' => true]);
}
if ($a === 'delete') { $p = jpath($b['id'] ?? ''); @unlink($p); @unlink(substr($p, 0, -4) . '.meta.php'); out(['ok' => true]); }
out(['error' => 'Unknown action'], 400);
