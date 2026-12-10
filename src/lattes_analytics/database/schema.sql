-- Lattes Analytics — esquema SQLite (versão 4, INC-04).
-- IDs Lattes e matrículas são TEXT. Desconhecido = NULL. Origem preservada em cada ocorrência.

CREATE TABLE researchers (
    id INTEGER PRIMARY KEY,
    lattes_id TEXT UNIQUE CHECK (lattes_id IS NULL OR (length(lattes_id) = 16 AND lattes_id NOT GLOB '*[^0-9]*')),
    lattes_id_status TEXT NOT NULL CHECK (lattes_id_status IN ('valid', 'invalid', 'missing')),
    name TEXT,
    name_normalized TEXT,
    citation_names TEXT,
    is_faculty INTEGER NOT NULL DEFAULT 0 CHECK (is_faculty IN (0, 1)),
    is_student INTEGER NOT NULL DEFAULT 0 CHECK (is_student IN (0, 1)),
    advisor_code TEXT,
    registry_updated_at TEXT,
    faculty_source_ref TEXT
);
CREATE INDEX idx_researchers_name_normalized ON researchers(name_normalized);
CREATE INDEX idx_researchers_roles ON researchers(is_faculty, is_student);

CREATE TABLE academic_enrollments (
    id INTEGER PRIMARY KEY,
    researcher_id INTEGER NOT NULL REFERENCES researchers(id),
    enrollment_number TEXT,
    level_raw TEXT,
    level TEXT,
    course_name TEXT,
    course_code TEXT,
    entry_raw TEXT,
    entry_year INTEGER,
    advisor_id INTEGER REFERENCES researchers(id),
    advisor_name_original TEXT,
    advisor_match_method TEXT,
    advisor_match_status TEXT NOT NULL,
    lattes_id_raw_status TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_line INTEGER NOT NULL,
    UNIQUE (source_file, source_line)
);
CREATE INDEX idx_enrollments_researcher ON academic_enrollments(researcher_id);
CREATE INDEX idx_enrollments_advisor ON academic_enrollments(advisor_id);
CREATE INDEX idx_enrollments_level_year ON academic_enrollments(level, entry_year);

CREATE TABLE curricula (
    id INTEGER PRIMARY KEY,
    researcher_id INTEGER REFERENCES researchers(id),
    file_name TEXT NOT NULL UNIQUE,
    file_sha256 TEXT NOT NULL,
    file_size INTEGER NOT NULL,
    lattes_id_from_file TEXT,
    lattes_id_internal TEXT,
    updated_at TEXT,
    updated_raw TEXT,
    status TEXT NOT NULL CHECK (status IN (
        'imported', 'parse_error', 'invalid_root', 'invalid_internal_id', 'id_mismatch',
        'duplicate_file', 'duplicate_id', 'orphan'
    )),
    replacement_char_count INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_curricula_researcher ON curricula(researcher_id);
CREATE INDEX idx_curricula_status ON curricula(status);

CREATE TABLE institutions (
    id INTEGER PRIMARY KEY,
    name_original TEXT NOT NULL UNIQUE,
    name_normalized TEXT NOT NULL,
    country TEXT
);
CREATE INDEX idx_institutions_normalized ON institutions(name_normalized);

CREATE TABLE academic_education (
    id INTEGER PRIMARY KEY,
    researcher_id INTEGER NOT NULL REFERENCES researchers(id),
    curriculum_id INTEGER NOT NULL REFERENCES curricula(id),
    institution_id INTEGER REFERENCES institutions(id),
    institution_code_local TEXT,
    institution_country TEXT,        -- INC-04: país declarado no currículo para o código local
    level TEXT NOT NULL,
    course_name TEXT,
    course_code TEXT,
    start_year INTEGER,
    end_year INTEGER,
    degree_year INTEGER,
    title TEXT,
    status TEXT,
    scholarship INTEGER CHECK (scholarship IN (0, 1)),
    agency TEXT,
    advisor_name TEXT,
    advisor_lattes_id TEXT,
    areas TEXT,                      -- INC-05: JSON das áreas declaradas (formação ou curso)
    area_source TEXT CHECK (area_source IN ('FORMACAO', 'CURSO')),
    partner_institutions TEXT,       -- INC-05: JSON de instituições adicionais declaradas
    type_raw TEXT,                   -- INC-05: atributo TIPO-* original da formação
    xml_ref TEXT NOT NULL,
    UNIQUE (curriculum_id, xml_ref)
);
CREATE INDEX idx_education_researcher ON academic_education(researcher_id);
CREATE INDEX idx_education_institution ON academic_education(institution_id);
CREATE INDEX idx_education_level ON academic_education(level);

CREATE TABLE professional_activities (
    id INTEGER PRIMARY KEY,
    researcher_id INTEGER NOT NULL REFERENCES researchers(id),
    curriculum_id INTEGER NOT NULL REFERENCES curricula(id),
    institution_id INTEGER REFERENCES institutions(id),
    institution_code_local TEXT,
    institution_country TEXT,        -- INC-04: país declarado no currículo para o código local
    activity_ref TEXT NOT NULL,
    position TEXT,
    position_other TEXT,
    employment_type TEXT,
    employment_type_other TEXT,
    is_employment INTEGER CHECK (is_employment IN (0, 1)),
    exclusive_dedication INTEGER CHECK (exclusive_dedication IN (0, 1)),
    weekly_hours TEXT,
    start_year INTEGER,
    start_month INTEGER,
    end_year INTEGER,
    end_month INTEGER,
    other_info TEXT,
    period_flag TEXT,                -- INC-04: indicador explícito de continuidade (FLAG-PERIODO)
    xml_ref TEXT NOT NULL,
    UNIQUE (curriculum_id, xml_ref)
);
CREATE INDEX idx_professional_researcher ON professional_activities(researcher_id);
CREATE INDEX idx_professional_institution ON professional_activities(institution_id);

-- INC-04: atividades associadas à atuação profissional (ensino, pesquisa, direção...).
CREATE TABLE professional_tasks (
    id INTEGER PRIMARY KEY,
    researcher_id INTEGER NOT NULL REFERENCES researchers(id),
    curriculum_id INTEGER NOT NULL REFERENCES curricula(id),
    activity_ref TEXT NOT NULL,      -- atuação (ATUACAO-PROFISSIONAL) de origem
    category TEXT NOT NULL,          -- tag original do agrupador
    description TEXT,
    unit TEXT,
    start_year INTEGER,
    end_year INTEGER,
    period_flag TEXT,
    xml_ref TEXT NOT NULL,
    UNIQUE (curriculum_id, xml_ref)
);
CREATE INDEX idx_professional_tasks_researcher ON professional_tasks(researcher_id);

-- INC-05: áreas de atuação gerais declaradas no currículo (DADOS-GERAIS/AREAS-DE-ATUACAO).
-- Caracterizam a pessoa, não uma formação ou vínculo específico.
CREATE TABLE research_areas (
    id INTEGER PRIMARY KEY,
    researcher_id INTEGER NOT NULL REFERENCES researchers(id),
    curriculum_id INTEGER NOT NULL REFERENCES curricula(id),
    major_area TEXT,
    area TEXT,
    subarea TEXT,
    specialty TEXT,
    xml_ref TEXT NOT NULL,
    UNIQUE (curriculum_id, xml_ref)
);
CREATE INDEX idx_research_areas_researcher ON research_areas(researcher_id);

-- Uma linha por ocorrência bruta (registro curricular). A deduplicação do INC-03 é calculada
-- na camada analítica sobre estas ocorrências, preservando todas as origens.
CREATE TABLE publications (
    id INTEGER PRIMARY KEY,
    category TEXT NOT NULL,
    category_group TEXT NOT NULL CHECK (category_group IN ('bibliographic', 'technical', 'artistic')),
    nature TEXT,
    title TEXT,
    title_normalized TEXT,
    year INTEGER,
    vehicle TEXT,
    vehicle_type TEXT,
    publisher TEXT,
    country TEXT,
    language TEXT,
    publication_status TEXT CHECK (publication_status IN ('published', 'accepted')),
    media TEXT,
    event_name TEXT,
    event_city TEXT,
    event_year INTEGER,
    event_classification TEXT,
    doi_raw TEXT,                    -- INC-03: valor original
    doi TEXT,                        -- INC-03: DOI sintaticamente válido e normalizado
    qualis_raw TEXT,                 -- INC-03: somente se explícito na fonte
    qualis_context TEXT              -- atributo de origem do valor Qualis
);
CREATE INDEX idx_publications_category_year ON publications(category, year);
CREATE INDEX idx_publications_doi ON publications(doi);
CREATE INDEX idx_publications_title_normalized ON publications(title_normalized);

CREATE TABLE publication_authors (
    id INTEGER PRIMARY KEY,
    publication_id INTEGER NOT NULL REFERENCES publications(id),
    researcher_id INTEGER REFERENCES researchers(id),
    declared_name TEXT,
    citation_name TEXT,
    author_order INTEGER,
    declared_lattes_id TEXT,
    association_method TEXT,
    association_status TEXT NOT NULL
);
CREATE INDEX idx_publication_authors_publication ON publication_authors(publication_id);
CREATE INDEX idx_publication_authors_researcher ON publication_authors(researcher_id);

CREATE TABLE publication_sources (
    id INTEGER PRIMARY KEY,
    publication_id INTEGER NOT NULL REFERENCES publications(id),
    curriculum_id INTEGER NOT NULL REFERENCES curricula(id),
    researcher_id INTEGER NOT NULL REFERENCES researchers(id),
    xml_ref TEXT NOT NULL,
    sequence TEXT,
    UNIQUE (curriculum_id, xml_ref)
);
CREATE INDEX idx_publication_sources_publication ON publication_sources(publication_id);
CREATE INDEX idx_publication_sources_researcher ON publication_sources(researcher_id);

CREATE TABLE projects (
    id INTEGER PRIMARY KEY,
    title TEXT,
    title_normalized TEXT,
    nature TEXT,
    start_year INTEGER,
    end_year INTEGER,
    situation TEXT,
    has_funders_section INTEGER NOT NULL DEFAULT 0 CHECK (has_funders_section IN (0, 1)),
    has_team_section INTEGER NOT NULL DEFAULT 0 CHECK (has_team_section IN (0, 1))
);
CREATE INDEX idx_projects_nature_situation ON projects(nature, situation);
CREATE INDEX idx_projects_title_normalized ON projects(title_normalized);

-- Tabela auxiliar (permitida em ARCHITECTURE.md): origens de cada projeto, preservadas
-- após futura consolidação.
CREATE TABLE project_sources (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    curriculum_id INTEGER NOT NULL REFERENCES curricula(id),
    researcher_id INTEGER NOT NULL REFERENCES researchers(id),
    institution_id INTEGER REFERENCES institutions(id),
    institution_country TEXT,        -- INC-04: país declarado da instituição da atuação
    participation_start_year INTEGER,
    participation_start_month INTEGER,
    participation_end_year INTEGER,
    participation_end_month INTEGER,
    xml_ref TEXT NOT NULL,
    sequence TEXT,
    UNIQUE (curriculum_id, xml_ref)
);
CREATE INDEX idx_project_sources_project ON project_sources(project_id);
CREATE INDEX idx_project_sources_researcher ON project_sources(researcher_id);

CREATE TABLE project_members (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    researcher_id INTEGER REFERENCES researchers(id),
    curriculum_id INTEGER NOT NULL REFERENCES curricula(id),
    declared_name TEXT,
    citation_name TEXT,
    member_order INTEGER,
    is_responsible INTEGER CHECK (is_responsible IN (0, 1)),
    declared_lattes_id TEXT,
    association_method TEXT,
    association_status TEXT NOT NULL
);
CREATE INDEX idx_project_members_project ON project_members(project_id);
CREATE INDEX idx_project_members_researcher ON project_members(researcher_id);

CREATE TABLE project_funders (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    institution_id INTEGER REFERENCES institutions(id),
    institution_code_local TEXT,
    institution_country TEXT,        -- INC-04: país declarado da instituição financiadora
    funding_nature TEXT,
    curriculum_id INTEGER NOT NULL REFERENCES curricula(id),
    xml_ref TEXT NOT NULL
);
CREATE INDEX idx_project_funders_project ON project_funders(project_id);
CREATE INDEX idx_project_funders_institution ON project_funders(institution_id);

CREATE TABLE events (
    id INTEGER PRIMARY KEY,
    name TEXT,
    event_type TEXT NOT NULL,
    year INTEGER,
    country TEXT,
    city TEXT
);
CREATE INDEX idx_events_type_year ON events(event_type, year);
CREATE INDEX idx_events_country ON events(country);

CREATE TABLE event_participations (
    id INTEGER PRIMARY KEY,
    event_id INTEGER NOT NULL REFERENCES events(id),
    researcher_id INTEGER NOT NULL REFERENCES researchers(id),
    curriculum_id INTEGER NOT NULL REFERENCES curricula(id),
    category TEXT NOT NULL,
    participation_form TEXT,
    participation_type TEXT,
    nature TEXT,
    title TEXT,
    xml_ref TEXT NOT NULL,
    UNIQUE (curriculum_id, xml_ref)
);
CREATE INDEX idx_event_participations_event ON event_participations(event_id);
CREATE INDEX idx_event_participations_researcher ON event_participations(researcher_id);
CREATE INDEX idx_event_participations_category ON event_participations(category);

-- INC-02: uma linha por filho direto de ORIENTACOES-EM-ANDAMENTO / ORIENTACOES-CONCLUIDAS
-- (ocorrência curricular bruta). Identidade do orientando e associação ao vínculo são
-- calculadas na camada analítica (dependem da data de referência e da configuração
-- institucional, que não exigem reimportação).
CREATE TABLE supervisions (
    id INTEGER PRIMARY KEY,
    advisor_id INTEGER NOT NULL REFERENCES researchers(id),  -- titular do currículo
    supervisee_id INTEGER REFERENCES researchers(id),  -- INC-01: ID válido conhecido (bruto)
    curriculum_id INTEGER NOT NULL REFERENCES curricula(id),
    container TEXT NOT NULL CHECK (container IN ('ORIENTACOES-EM-ANDAMENTO', 'ORIENTACOES-CONCLUIDAS')),
    category TEXT NOT NULL,          -- tag original
    level TEXT NOT NULL,             -- categoria derivada da tag (DESCONHECIDA se não mapeada)
    detail_category TEXT,            -- categoria reconhecida em NATUREZA/TIPO (quando houver)
    category_group TEXT NOT NULL,    -- categoria analítica efetiva
    modality TEXT,                   -- ACADEMICO | PROFISSIONAL quando explícito em TIPO
    situation TEXT NOT NULL CHECK (situation IN ('CONCLUIDA', 'EM_ANDAMENTO')),
    nature TEXT,
    supervision_type TEXT,
    title TEXT,
    year INTEGER,
    supervisee_name TEXT,
    supervisee_lattes_id_declared TEXT,
    supervisee_association_method TEXT,
    institution_id INTEGER REFERENCES institutions(id),
    institution_name TEXT,
    institution_code TEXT,
    course_name TEXT,
    course_code TEXT,
    advisor_role TEXT,               -- valor original de TIPO-DE-ORIENTACAO
    role TEXT NOT NULL CHECK (role IN ('ORIENTADOR', 'COORIENTADOR', 'DESCONHECIDO')),
    other_category_raw TEXT,         -- TIPO-DE-ORIENTACAO-CONCLUIDA (não equivale a papel)
    field_conflicts TEXT,            -- JSON: campos com aliases conflitantes
    scholarship INTEGER CHECK (scholarship IN (0, 1)),
    agency TEXT,
    xml_ref TEXT NOT NULL,
    UNIQUE (curriculum_id, xml_ref)
);
CREATE INDEX idx_supervisions_advisor ON supervisions(advisor_id);
CREATE INDEX idx_supervisions_supervisee ON supervisions(supervisee_id);
CREATE INDEX idx_supervisions_level_year ON supervisions(level, year);
CREATE INDEX idx_supervisions_group ON supervisions(category_group, situation);

-- INC-02: datas de atualização do CSV (evidência secundária); uma linha por linha CSV.
CREATE TABLE registry_update_dates (
    id INTEGER PRIMARY KEY,
    researcher_id INTEGER NOT NULL REFERENCES researchers(id),
    value_raw TEXT,
    value_date TEXT,                 -- ISO YYYY-MM-DD quando válida
    source_ref TEXT NOT NULL
);
CREATE INDEX idx_registry_update_dates_researcher ON registry_update_dates(researcher_id);

-- INC-02: U+FFFD nos CSVs, contado separadamente (cabeçalho x dados).
CREATE TABLE csv_quality (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL UNIQUE,
    file_name TEXT NOT NULL,
    data_rows INTEGER NOT NULL,
    header_replacement_chars INTEGER NOT NULL,
    rows_with_replacement INTEGER NOT NULL,
    data_replacement_chars INTEGER NOT NULL
);

CREATE TABLE import_runs (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    trigger TEXT NOT NULL,
    app_version TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    source_manifest TEXT NOT NULL,
    counts TEXT NOT NULL,
    duration_seconds REAL
);

CREATE TABLE import_issues (
    id INTEGER PRIMARY KEY,
    import_run_id INTEGER REFERENCES import_runs(id),
    source TEXT NOT NULL,
    reference TEXT,
    category TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('info', 'warning', 'error')),
    description TEXT NOT NULL
);
CREATE INDEX idx_import_issues_run ON import_issues(import_run_id);
CREATE INDEX idx_import_issues_category ON import_issues(severity, category);
