<?php
require __DIR__ . '/common.php';
@set_time_limit(200);
$c = auth();
if (empty($c['key'])) out(['error' => 'Add your Gemini API key in Settings first'], 400);
$b = body(); $a = action();

function gem($key, $model, $payload) {
  foreach (['v1beta', 'v1'] as $ver) {
    $ch = curl_init("https://generativelanguage.googleapis.com/$ver/models/$model:generateContent");
    curl_setopt_array($ch, [CURLOPT_POST => true, CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 180, CURLOPT_CONNECTTIMEOUT => 20,
      CURLOPT_HTTPHEADER => ['Content-Type: application/json', 'x-goog-api-key: ' . $key], CURLOPT_POSTFIELDS => json_encode($payload)]);
    $r = curl_exec($ch); $code = curl_getinfo($ch, CURLINFO_HTTP_CODE); $err = curl_error($ch); curl_close($ch);
    if ($r === false) return [0, ['error' => ['message' => 'Could not reach Google: ' . $err]]];
    $j = json_decode($r, true) ?: [];
    if ($code == 404 && $ver === 'v1beta') continue;
    return [$code, $j];
  }
}
function fail($code, $j) {
  $m = $j['error']['message'] ?? 'Unknown error';
  if ($code == 401 || $code == 403 || stripos($m, 'API key') !== false) out(['error' => 'Google did not accept the API key. Check it in Settings. (' . $m . ')'], 400);
  if ($code == 429) out(['error' => 'Google limit reached. Make sure billing is turned on for your key, or wait a minute. (' . $m . ')'], 429);
  out(['error' => 'Gemini error: ' . $m], 502);
}

if ($a === 'image') {
  $img = (string)($b['image'] ?? ''); $prompt = (string)($b['prompt'] ?? '');
  if ($img === '' || $prompt === '') out(['error' => 'Missing photo or instructions'], 400);
  $aspect = (string)($b['aspect'] ?? '');
  $parts = [['text' => $prompt], ['inline_data' => ['mime_type' => 'image/jpeg', 'data' => $img]]];
  $last = [0, []];
  foreach (['gemini-3.1-flash-image', 'gemini-3.1-flash-image-preview', 'gemini-2.5-flash-image'] as $model) {
    foreach ([true, false] as $withAspect) {
      $gc = ['responseModalities' => ['TEXT', 'IMAGE']];
      if ($withAspect && $aspect !== '') $gc['imageConfig'] = ['aspectRatio' => $aspect];
      [$code, $j] = gem($c['key'], $model, ['contents' => [['role' => 'user', 'parts' => $parts]], 'generationConfig' => $gc]);
      $last = [$code, $j];
      if ($code == 200) {
        $text = '';
        foreach (($j['candidates'][0]['content']['parts'] ?? []) as $p) {
          $d = $p['inlineData'] ?? $p['inline_data'] ?? null;
          if ($d && !empty($d['data'])) out(['image' => $d['data'], 'mime' => $d['mimeType'] ?? $d['mime_type'] ?? 'image/png', 'model' => $model]);
          if (!empty($p['text'])) $text .= $p['text'];
        }
        $why = $j['candidates'][0]['finishReason'] ?? ($j['promptFeedback']['blockReason'] ?? '');
        out(['error' => 'Gemini did not return a picture' . ($why ? " ($why)" : '') . ($text ? ': ' . mb_substr($text, 0, 200) : '') . '. Tap Redo to try again.'], 502);
      }
      if ($code == 400 && $withAspect && stripos($j['error']['message'] ?? '', 'aspect') !== false) continue;
      break;
    }
    if ($code != 404) break;
  }
  fail($last[0], $last[1]);
}

if ($a === 'text') {
  $prompt = (string)($b['prompt'] ?? ''); if ($prompt === '') out(['error' => 'Missing prompt'], 400);
  $parts = [['text' => $prompt]];
  foreach (array_slice((array)($b['images'] ?? []), 0, 3) as $im) $parts[] = ['inline_data' => ['mime_type' => 'image/jpeg', 'data' => (string)$im]];
  $last = [0, []];
  foreach (['gemini-flash-latest', 'gemini-3-flash', 'gemini-2.5-flash'] as $model) {
    [$code, $j] = gem($c['key'], $model, ['contents' => [['role' => 'user', 'parts' => $parts]], 'generationConfig' => ['responseMimeType' => 'application/json']]);
    $last = [$code, $j];
    if ($code == 200) { $t = ''; foreach (($j['candidates'][0]['content']['parts'] ?? []) as $p) $t .= $p['text'] ?? ''; out(['text' => $t]); }
    if ($code != 404) break;
  }
  fail($last[0], $last[1]);
}
out(['error' => 'Unknown action'], 400);
