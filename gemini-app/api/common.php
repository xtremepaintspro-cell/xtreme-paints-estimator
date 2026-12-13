<?php
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');
define('DATA', __DIR__ . '/data');
foreach ([DATA, DATA . '/jobs'] as $d) { if (!is_dir($d)) @mkdir($d, 0750, true); }
if (!is_file(DATA . '/.htaccess')) @file_put_contents(DATA . '/.htaccess', "<IfModule mod_authz_core.c>\nRequire all denied\n</IfModule>\n<IfModule !mod_authz_core.c>\nDeny from all\n</IfModule>\n");
if (!is_file(DATA . '/index.html')) @file_put_contents(DATA . '/index.html', '');
const GUARD = "<?php exit; ?>\n";
function read_store($f) { if (!is_file($f)) return null; $s = file_get_contents($f); if (strpos($s, GUARD) === 0) $s = substr($s, strlen(GUARD)); return json_decode($s, true); }
function write_store($f, $v) { return file_put_contents($f, GUARD . json_encode($v, JSON_UNESCAPED_SLASHES), LOCK_EX) !== false; }
function cfg() { return read_store(DATA . '/config.php') ?: []; }
function save_cfg($c) { if (!write_store(DATA . '/config.php', $c)) out(['error' => 'Could not save settings on the server'], 500); }
function out($a, $code = 200) { http_response_code($code); echo json_encode($a, JSON_UNESCAPED_SLASHES); exit; }
function body() { static $b = null; if ($b === null) { $b = json_decode(file_get_contents('php://input'), true); if (!is_array($b)) $b = []; } return $b; }
function action() { $b = body(); return $b['a'] ?? ($_GET['a'] ?? ''); }
function auth() {
  $c = cfg(); $p = $_SERVER['HTTP_X_PASS'] ?? '';
  if (empty($c['pass'])) out(['error' => 'setup'], 401);
  if ($p === '' || !password_verify($p, $c['pass'])) { usleep(500000); out(['error' => 'Wrong passcode'], 401); }
  return $c;
}
