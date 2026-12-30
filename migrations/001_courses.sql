CREATE TABLE IF NOT EXISTS courses (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    quarter_id   INT NOT NULL,
    day_of_week  INT NOT NULL CHECK (day_of_week BETWEEN 1 AND 6),
    period       INT NOT NULL CHECK (period BETWEEN 1 AND 5),
    subject_name VARCHAR(255) COLLATE utf8mb4_bin NOT NULL,
    UNIQUE KEY uq_course_slot (quarter_id, day_of_week, period, subject_name),
    FOREIGN KEY (quarter_id) REFERENCES quarters(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
