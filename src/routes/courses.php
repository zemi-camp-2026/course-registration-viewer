<?php
function courseCatalogStatus(int $year): array {
    $stmt = getDB()->prepare('SELECT q.quarter, COUNT(c.id) AS count FROM quarters q LEFT JOIN courses c ON c.quarter_id = q.id WHERE q.year = ? GROUP BY q.quarter ORDER BY q.quarter');
    $stmt->execute([$year]);
    $counts = [];
    foreach ($stmt->fetchAll() as $row) $counts[(int) $row['quarter']] = (int) $row['count'];
    return ['year' => $year, 'counts' => (object) $counts, 'total' => array_sum($counts)];
}

$routes[] = [
    'method' => 'GET',
    'path' => '/api/courses/:year',
    'handler' => function ($params, $query, $body) {
        requireLogin();
        jsonResponse(200, courseCatalogStatus((int) $params['year']));
    },
];

$routes[] = [
    'method' => 'PUT',
    'path' => '/api/courses/:year',
    'handler' => function ($params, $query, $body) {
        $user = requireLogin();
        if ($user['password_hash'] === null) throw new HttpError(403, '先にパスワードを設定してください');
        $year = (int) $params['year'];
        $entries = $body['entries'] ?? null;
        if (!is_array($entries) || count($entries) < 1 || count($entries) > 10000) {
            throw new HttpError(400, '授業データは1〜10000件で指定してください');
        }
        $validated = [];
        foreach ($entries as $entry) {
            if (!is_array($entry)) throw new HttpError(400, '授業データの形式が不正です');
            $quarter = $entry['quarter'] ?? null;
            $day = $entry['day'] ?? null;
            $period = $entry['period'] ?? null;
            $name = $entry['subject_name'] ?? null;
            if (!is_int($quarter) || $quarter < 1 || $quarter > 4 || !is_int($day) || !is_int($period) || !is_string($name)) {
                throw new HttpError(400, '授業データの形式が不正です');
            }
            validateCell($day, $period);
            $name = trim($name);
            if ($name === '' || mb_strlen($name) > 255) throw new HttpError(400, '科目名は1〜255文字で指定してください');
            $validated[] = [$quarter, $day, $period, $name];
        }
        $pdo = getDB();
        $pdo->beginTransaction();
        try {
            $stmt = $pdo->prepare('SELECT id, quarter FROM quarters WHERE year = ? ORDER BY quarter FOR UPDATE');
            $stmt->execute([$year]);
            $quarters = [];
            foreach ($stmt->fetchAll() as $row) $quarters[(int) $row['quarter']] = (int) $row['id'];
            if (count($quarters) !== 4) throw new HttpError(400, '対象年度の1Q〜4Qを先に作成してください');
            $status = courseCatalogStatus($year);
            if ($status['total'] > 0 && !$user['is_admin']) throw new HttpError(403, '登録済みの授業マスタは管理者のみ更新できます');
            if ($status['total'] > 0 && ($body['replace'] ?? false) !== true) throw new HttpError(409, '登録済みです。再読み込みして上書きを確認してください');
            $del = $pdo->prepare('DELETE c FROM courses c JOIN quarters q ON q.id = c.quarter_id WHERE q.year = ?');
            $del->execute([$year]);
            $ins = $pdo->prepare('INSERT INTO courses (quarter_id, day_of_week, period, subject_name) VALUES (?, ?, ?, ?) ON DUPLICATE KEY UPDATE id = id');
            foreach ($validated as [$quarter, $day, $period, $name]) $ins->execute([$quarters[$quarter], $day, $period, $name]);
            $status = courseCatalogStatus($year);
            $pdo->commit();
            jsonResponse(200, $status);
        } catch (Exception $e) {
            $pdo->rollBack();
            throw $e;
        }
    },
];
