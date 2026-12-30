<?php
// 時間割 API（5エンドポイント）

// ---- 科目名サジェスト（認証不要） ----

$routes[] = [
    'method' => 'GET',
    'path'   => '/api/subjects/suggest',
    'handler' => function ($params, $query, $body) {
        $quarterId = resolveQuarterId($query);
        getQuarterOr404($quarterId);
        $pdo  = getDB();
        $stmt = $pdo->prepare(
            'SELECT day_of_week, period, subject_name, SUM(cnt) AS cnt FROM (
                 SELECT day_of_week, period, subject_name COLLATE utf8mb4_bin AS subject_name, 1 AS cnt FROM schedule_entries
                 WHERE quarter_id = ? AND subject_name != \'\'
                 UNION ALL
                 SELECT day_of_week, period, subject_name, 0 AS cnt FROM courses WHERE quarter_id = ?
             ) AS candidates
             GROUP BY day_of_week, period, subject_name
             ORDER BY cnt DESC, subject_name'
        );
        $stmt->execute([$quarterId, $quarterId]);
        $grouped = [];
        foreach ($stmt->fetchAll() as $row) {
            $key = $row['day_of_week'] . '-' . $row['period'];
            $grouped[$key][] = ['name' => $row['subject_name'], 'count' => (int) $row['cnt']];
        }
        jsonResponse(200, ['cells' => $grouped]);
    },
];

// ---- 閲覧（認証不要 = スポット表示にも使用） ----

$routes[] = [
    'method' => 'GET',
    'path'   => '/api/users/:id/schedule',
    'handler' => function ($params, $query, $body) {
        $quarterId = resolveQuarterId($query);
        $q = getQuarterOr404($quarterId);
        $pdo  = getDB();
        $stmt = $pdo->prepare('SELECT * FROM users WHERE id = ? AND is_active = 1');
        $stmt->execute([$params['id']]);
        $u = $stmt->fetch();
        if (!$u) throw new HttpError(404, 'ユーザーが見つかりません');
        $schedule = userSchedule((int) $u['id'], (int) $q['id']);
        jsonResponse(200, array_merge(
            ['user' => publicUser($u), 'quarter' => quarterJson($q)],
            $schedule
        ));
    },
];

// ---- 編集（認証必須・本人のみ） ----

// 一括保存: entries を丸ごと置き換える
$routes[] = [
    'method' => 'PUT',
    'path'   => '/api/users/:id/schedule',
    'handler' => function ($params, $query, $body) {
        $user      = requireSelf((int) $params['id']);
        $quarterId = resolveQuarterId($query);
        getQuarterOr404($quarterId);
        $entries = $body['entries'] ?? null;
        if (!is_array($entries)) throw new HttpError(400, 'entries (配列) が必要です');
        foreach ($entries as $e) validateCell($e['day'], $e['period']);

        $pdo = getDB();
        $pdo->beginTransaction();
        try {
            $del = $pdo->prepare('DELETE FROM schedule_entries WHERE user_id = ? AND quarter_id = ?');
            $del->execute([(int) $user['id'], $quarterId]);

            $ins = $pdo->prepare(
                'INSERT IGNORE INTO schedule_entries (user_id, quarter_id, day_of_week, period, subject_name) VALUES (?, ?, ?, ?, ?)'
            );
            foreach ($entries as $e) {
                $subjectName = trim($e['subject_name'] ?? '');
                if ($subjectName === '') {
                    throw new HttpError(400, '科目名は必須です');
                }
                $ins->execute([(int) $user['id'], $quarterId, (int) $e['day'], (int) $e['period'], $subjectName]);
            }
            $pdo->commit();
        } catch (Exception $e) {
            $pdo->rollBack();
            throw $e;
        }
        jsonResponse(200, userSchedule((int) $user['id'], $quarterId));
    },
];

// コマ1つ登録/更新
$routes[] = [
    'method' => 'POST',
    'path'   => '/api/users/:id/schedule/cell',
    'handler' => function ($params, $query, $body) {
        $user      = requireSelf((int) $params['id']);
        $quarterId = resolveQuarterId($query);
        getQuarterOr404($quarterId);
        $day         = $body['day'] ?? null;
        $period      = $body['period'] ?? null;
        $subjectName = trim($body['subject_name'] ?? '');
        validateCell($day, $period);
        if ($subjectName === '') {
            throw new HttpError(400, '科目名は必須です');
        }

        $pdo  = getDB();
        $stmt = $pdo->prepare(
            'INSERT INTO schedule_entries (user_id, quarter_id, day_of_week, period, subject_name)
             VALUES (?, ?, ?, ?, ?)
             ON DUPLICATE KEY UPDATE subject_name = VALUES(subject_name)'
        );
        $stmt->execute([(int) $user['id'], $quarterId, (int) $day, (int) $period, $subjectName]);
        jsonResponse(201, userSchedule((int) $user['id'], $quarterId));
    },
];

// コマ1つ削除
$routes[] = [
    'method' => 'DELETE',
    'path'   => '/api/users/:id/schedule/cell',
    'handler' => function ($params, $query, $body) {
        $user      = requireSelf((int) $params['id']);
        $quarterId = resolveQuarterId($query);
        $day    = $body['day'] ?? $query['day'] ?? null;
        $period = $body['period'] ?? $query['period'] ?? null;
        validateCell($day, $period);

        $pdo  = getDB();
        $stmt = $pdo->prepare(
            'DELETE FROM schedule_entries WHERE user_id = ? AND quarter_id = ? AND day_of_week = ? AND period = ?'
        );
        $stmt->execute([(int) $user['id'], $quarterId, (int) $day, (int) $period]);
        jsonResponse(200, userSchedule((int) $user['id'], $quarterId));
    },
];
