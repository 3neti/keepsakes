<?php

declare(strict_types=1);

use LBHurtado\XChange\Data\Keepsake\InstanceKeepsakeContribution;
use LBHurtado\XChange\Data\Keepsake\InstanceKeepsakePlan;
use LBHurtado\XChange\Services\Keepsake\CanonicalKeepsakeJson;
use LBHurtado\XChange\Services\Keepsake\InstanceKeepsakeArchiveWriter;
use LBHurtado\XChange\Services\Keepsake\InstanceKeepsakeCrypto;
use LBHurtado\XChange\Services\Keepsake\InstanceKeepsakeSchemaValidator;
use LBHurtado\XChange\Services\Keepsake\VerifyInstanceKeepsakeArchive;

require $argv[1];
umask(0077);
$crypto = new InstanceKeepsakeCrypto;
$archive = 'archive/instance-keepsake.xck';
if ($argv[2] === 'key') {
    $keys = $crypto->generateKeyPair();
    file_put_contents('test.key', $keys['keypair'], LOCK_EX);
    file_put_contents('wrong.key', $crypto->generateKeyPair()['keypair'], LOCK_EX);
    file_put_contents('test.pub', $keys['public_key']);

    exit;
}
if (in_array($argv[2], ['verify', 'wrong-key'], true)) {
    $key = $argv[2] === 'verify' ? '../../test.key' : '../../wrong.key';
    $receipt = (new VerifyInstanceKeepsakeArchive($crypto))->handle($archive, $key, $argv[3], 'extracted');
    file_put_contents('verification.json', json_encode($receipt, JSON_THROW_ON_ERROR));

    exit;
}
if ($argv[2] !== 'fixture') {
    throw new InvalidArgumentException;
}
$json = new CanonicalKeepsakeJson;
$input = json_decode(stream_get_contents(STDIN), true, flags: JSON_THROW_ON_ERROR);
$parts = [];
$total = 0;
$count = 0;
foreach ($input as $key => $section) {
    $files = [];
    foreach ($section['documents'] as $path => $doc) {
        $files[$path] = $json->encode($doc);
    }
    $artifacts = [];
    foreach ($section['images'] ?? [] as $path => $data) {
        $bytes = base64_decode($data, true);
        $total += strlen($bytes);
        $count++;
        $artifacts[] = ['path' => $path, 'contents' => $bytes, 'size' => strlen($bytes),
            'sha256' => hash('sha256', $bytes), 'source' => 'durable', 'mime_type' => 'image/png'];
    }
    $parts[] = new InstanceKeepsakeContribution($key, 1, null, $files, artifacts: $artifacts);
}
$plan = new InstanceKeepsakePlan($json->hash($input), '2026-01-01T00:00:00Z', $parts,
    isset($input['accounts']) ? 1 : 0, count($input['pay-codes']['documents']['snapshot/pay-codes.json']['pay_codes']), $count, $total, 0);
$writer = new InstanceKeepsakeArchiveWriter($json, $crypto, new InstanceKeepsakeSchemaValidator);
$result = $writer->write($plan, file_get_contents('../../test.pub'));
$encryptedPath = $result['encrypted_path'];
try {
    if (! copy($result['encrypted_path'], $archive)) {
        throw new RuntimeException('Fixture copy failed');
    }
    unset($result['encrypted_path']);
    echo json_encode($result, JSON_THROW_ON_ERROR);
} finally {
    $writer->cleanup($encryptedPath);
}
