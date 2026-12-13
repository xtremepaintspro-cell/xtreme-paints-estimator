<?php
require __DIR__ . '/common.php';
$a = action(); $b = body();
if ($a === 'status') { $c = cfg(); out(['setup' => !empty($c['pass'])]); }
if ($a === 'setup') {
  $c = cfg(); if (!empty($c['pass'])) out(['error' => 'Passcode already set'], 409);
  $p = (string)($b['pass'] ?? ''); if (strlen($p) < 4) out(['error' => 'Use at least 4 characters'], 400);
  $c['pass'] = password_hash($p, PASSWORD_DEFAULT); save_cfg($c); out(['ok' => true]);
}
$c = auth();
if ($a === 'check') out(['ok' => true, 'hasKey' => !empty($c['key']), 'company' => $c['company'] ?? new stdClass()]);
if ($a === 'key') {
  $k = trim((string)($b['key'] ?? ''));
  if ($k === '') { unset($c['key']); save_cfg($c); out(['ok' => true, 'hasKey' => false]); }
  if (strlen($k) < 20 || strlen($k) > 300 || preg_match('/\s/', $k)) out(['error' => 'That does not look like a Gemini API key'], 400);
  $c['key'] = $k; save_cfg($c); out(['ok' => true, 'hasKey' => true]);
}
if ($a === 'company') {
  $co = $b['company'] ?? []; if (!is_array($co)) out(['error' => 'Bad data'], 400);
  if (isset($co['logo']) && strlen($co['logo']) > 3000000) out(['error' => 'Logo file is too large'], 400);
  $c['company'] = $co; save_cfg($c); out(['ok' => true]);
}
if ($a === 'pass') {
  $p = (string)($b['pass'] ?? ''); if (strlen($p) < 4) out(['error' => 'Use at least 4 characters'], 400);
  $c['pass'] = password_hash($p, PASSWORD_DEFAULT); save_cfg($c); out(['ok' => true]);
}
out(['error' => 'Unknown action'], 400);
