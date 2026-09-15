-- Migration 0001's schema, frozen in plan 2a task 1.
-- Captured with pg_dump --schema-only from SQLModel.metadata.create_all()
-- run against the models of commit a721d07. Never edit this file: a schema
-- change is a new migration.

CREATE TABLE public.alerts (
    id integer NOT NULL,
    ts timestamp with time zone NOT NULL,
    severity character varying(32) NOT NULL,
    kind character varying(32) NOT NULL,
    entity character varying(32),
    entity_id character varying(64),
    message character varying(512) NOT NULL,
    acknowledged_by integer,
    acknowledged_at timestamp with time zone
);

CREATE SEQUENCE public.alerts_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.alerts_id_seq OWNED BY public.alerts.id;

CREATE TABLE public.audit_log (
    id integer NOT NULL,
    ts timestamp with time zone NOT NULL,
    user_id integer,
    action character varying(64) NOT NULL,
    entity character varying(32),
    entity_id character varying(64),
    detail jsonb,
    ip character varying(45)
);

CREATE SEQUENCE public.audit_log_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.audit_log_id_seq OWNED BY public.audit_log.id;

CREATE TABLE public.cards (
    uid character varying(32) NOT NULL,
    label character varying(64),
    status character varying(32) DEFAULT 'available'::character varying NOT NULL,
    issued_at timestamp with time zone NOT NULL,
    blocked_reason character varying(256)
);

CREATE TABLE public.detections (
    ts timestamp with time zone NOT NULL,
    event_id uuid NOT NULL,
    gate_id character varying(64) NOT NULL,
    session_id integer,
    direction character varying(8),
    plate_text character varying(24),
    plate_norm character varying(16),
    plate_conf double precision,
    vehicle_type character varying(32),
    type_conf double precision,
    color_name character varying(32),
    color_hex character varying(7),
    bbox jsonb,
    image_ref character varying(512),
    sim boolean DEFAULT false NOT NULL
);

CREATE TABLE public.fee_policy (
    id integer NOT NULL,
    name character varying(64) NOT NULL,
    free_minutes integer DEFAULT 15 NOT NULL,
    first_block_minutes integer DEFAULT 60 NOT NULL,
    first_block_fee integer DEFAULT 10000 NOT NULL,
    additional_block_minutes integer DEFAULT 60 NOT NULL,
    additional_block_fee integer DEFAULT 10000 NOT NULL,
    daily_cap integer,
    currency character varying(3) DEFAULT 'VND'::character varying NOT NULL,
    is_active boolean DEFAULT true NOT NULL
);

CREATE SEQUENCE public.fee_policy_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.fee_policy_id_seq OWNED BY public.fee_policy.id;

CREATE TABLE public.gate_status (
    gate_id character varying(64) NOT NULL,
    barrier character varying(32),
    online boolean DEFAULT false NOT NULL,
    last_action character varying(16),
    last_reason character varying(256),
    updated_at timestamp with time zone NOT NULL
);

CREATE TABLE public.node_health (
    ts timestamp with time zone NOT NULL,
    node_id character varying(64) NOT NULL,
    online boolean NOT NULL,
    cpu_pct double precision,
    mem_pct double precision,
    temp_c double precision,
    rssi integer,
    fw_version character varying(32)
);

CREATE TABLE public.nodes (
    id character varying(64) NOT NULL,
    kind character varying(32) NOT NULL,
    label character varying(64),
    fw_version character varying(32),
    ip character varying(45),
    last_seen timestamp with time zone,
    online boolean DEFAULT false NOT NULL,
    config jsonb,
    created_at timestamp with time zone NOT NULL
);

CREATE TABLE public.sensor_readings (
    ts timestamp with time zone NOT NULL,
    node_id character varying(64) NOT NULL,
    sensor_index integer NOT NULL,
    slot_id integer,
    distance_mm integer NOT NULL,
    raw_state character varying(32) NOT NULL,
    sim boolean DEFAULT false NOT NULL
);

CREATE TABLE public.sessions (
    id integer NOT NULL,
    card_uid character varying(32),
    vehicle_id integer,
    slot_id integer,
    link_confidence character varying(32),
    plate_in character varying(16),
    plate_in_conf double precision,
    plate_out character varying(16),
    plate_out_conf double precision,
    plate_in_original character varying(16),
    vehicle_type character varying(32),
    color_name character varying(32),
    color_hex character varying(7),
    entry_gate character varying(64),
    exit_gate character varying(64),
    entry_ts timestamp with time zone,
    exit_ts timestamp with time zone,
    duration_s integer,
    fee integer,
    status character varying(32) DEFAULT 'pending'::character varying NOT NULL,
    needs_review boolean DEFAULT false NOT NULL,
    mismatch_flag boolean DEFAULT false NOT NULL,
    sim boolean DEFAULT false NOT NULL,
    image_in_ref character varying(512),
    image_out_ref character varying(512),
    plate_crop_in_ref character varying(512),
    plate_crop_out_ref character varying(512),
    created_at timestamp with time zone NOT NULL
);

CREATE SEQUENCE public.sessions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.sessions_id_seq OWNED BY public.sessions.id;

CREATE TABLE public.slot_events (
    ts timestamp with time zone NOT NULL,
    slot_id integer NOT NULL,
    source character varying(32) NOT NULL,
    event_id uuid NOT NULL,
    state character varying(32) NOT NULL,
    fill_ratio double precision,
    distance_mm integer,
    confidence double precision,
    node_id character varying(64),
    sim boolean DEFAULT false NOT NULL,
    note character varying(256)
);

CREATE TABLE public.slot_state (
    slot_id integer NOT NULL,
    state character varying(32) DEFAULT 'unknown'::character varying NOT NULL,
    fill_ratio double precision,
    distance_mm integer,
    source character varying(32),
    confidence double precision,
    updated_at timestamp with time zone NOT NULL,
    camera_state character varying(32),
    camera_updated_at timestamp with time zone,
    camera_fill_ratio double precision,
    ultrasonic_state character varying(32),
    ultrasonic_updated_at timestamp with time zone,
    ultrasonic_distance_mm integer
);

CREATE TABLE public.slots (
    id integer NOT NULL,
    zone_id integer NOT NULL,
    code character varying(16) NOT NULL,
    polygon jsonb,
    sonar_node_id character varying(64),
    sonar_index integer,
    primary_source character varying(32) DEFAULT 'camera'::character varying NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone NOT NULL
);

CREATE SEQUENCE public.slots_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.slots_id_seq OWNED BY public.slots.id;

CREATE TABLE public.users (
    id integer NOT NULL,
    username character varying(64) NOT NULL,
    password_hash character varying(255) NOT NULL,
    role character varying(32) DEFAULT 'viewer'::character varying NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone NOT NULL
);

CREATE SEQUENCE public.users_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.users_id_seq OWNED BY public.users.id;

CREATE TABLE public.vehicles (
    id integer NOT NULL,
    plate_norm character varying(16) NOT NULL,
    plate_text character varying(24),
    vehicle_type character varying(32),
    color_name character varying(32),
    color_hex character varying(7),
    first_seen timestamp with time zone NOT NULL,
    last_seen timestamp with time zone NOT NULL,
    visit_count integer DEFAULT 0 NOT NULL,
    inconsistent boolean DEFAULT false NOT NULL
);

CREATE SEQUENCE public.vehicles_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.vehicles_id_seq OWNED BY public.vehicles.id;

CREATE TABLE public.zones (
    id integer NOT NULL,
    name character varying(64) NOT NULL,
    camera_url character varying(512),
    calibration_frame_ref character varying(512),
    node_id character varying(64),
    created_at timestamp with time zone NOT NULL
);

CREATE SEQUENCE public.zones_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.zones_id_seq OWNED BY public.zones.id;

ALTER TABLE ONLY public.alerts ALTER COLUMN id SET DEFAULT nextval('public.alerts_id_seq'::regclass);

ALTER TABLE ONLY public.audit_log ALTER COLUMN id SET DEFAULT nextval('public.audit_log_id_seq'::regclass);

ALTER TABLE ONLY public.fee_policy ALTER COLUMN id SET DEFAULT nextval('public.fee_policy_id_seq'::regclass);

ALTER TABLE ONLY public.sessions ALTER COLUMN id SET DEFAULT nextval('public.sessions_id_seq'::regclass);

ALTER TABLE ONLY public.slots ALTER COLUMN id SET DEFAULT nextval('public.slots_id_seq'::regclass);

ALTER TABLE ONLY public.users ALTER COLUMN id SET DEFAULT nextval('public.users_id_seq'::regclass);

ALTER TABLE ONLY public.vehicles ALTER COLUMN id SET DEFAULT nextval('public.vehicles_id_seq'::regclass);

ALTER TABLE ONLY public.zones ALTER COLUMN id SET DEFAULT nextval('public.zones_id_seq'::regclass);

ALTER TABLE ONLY public.alerts
    ADD CONSTRAINT alerts_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.audit_log
    ADD CONSTRAINT audit_log_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.cards
    ADD CONSTRAINT cards_pkey PRIMARY KEY (uid);

ALTER TABLE ONLY public.detections
    ADD CONSTRAINT detections_pkey PRIMARY KEY (ts, event_id);

ALTER TABLE ONLY public.fee_policy
    ADD CONSTRAINT fee_policy_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.gate_status
    ADD CONSTRAINT gate_status_pkey PRIMARY KEY (gate_id);

ALTER TABLE ONLY public.node_health
    ADD CONSTRAINT node_health_pkey PRIMARY KEY (ts, node_id);

ALTER TABLE ONLY public.nodes
    ADD CONSTRAINT nodes_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.sensor_readings
    ADD CONSTRAINT sensor_readings_pkey PRIMARY KEY (ts, node_id, sensor_index);

ALTER TABLE ONLY public.sessions
    ADD CONSTRAINT sessions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.slot_events
    ADD CONSTRAINT slot_events_pkey PRIMARY KEY (ts, slot_id, source, event_id);

ALTER TABLE ONLY public.slot_state
    ADD CONSTRAINT slot_state_pkey PRIMARY KEY (slot_id);

ALTER TABLE ONLY public.slots
    ADD CONSTRAINT slots_code_key UNIQUE (code);

ALTER TABLE ONLY public.slots
    ADD CONSTRAINT slots_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_username_key UNIQUE (username);

ALTER TABLE ONLY public.vehicles
    ADD CONSTRAINT vehicles_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.vehicles
    ADD CONSTRAINT vehicles_plate_norm_key UNIQUE (plate_norm);

ALTER TABLE ONLY public.zones
    ADD CONSTRAINT zones_pkey PRIMARY KEY (id);

CREATE INDEX ix_alerts_kind ON public.alerts USING btree (kind);

CREATE INDEX ix_alerts_ts ON public.alerts USING btree (ts);

CREATE INDEX ix_audit_log_action ON public.audit_log USING btree (action);

CREATE INDEX ix_audit_log_ts ON public.audit_log USING btree (ts);

CREATE INDEX ix_audit_log_user_id ON public.audit_log USING btree (user_id);

CREATE INDEX ix_nodes_last_seen ON public.nodes USING btree (last_seen);

CREATE INDEX ix_sessions_card_uid ON public.sessions USING btree (card_uid);

CREATE INDEX ix_sessions_created_at ON public.sessions USING btree (created_at);

CREATE INDEX ix_sessions_entry_ts ON public.sessions USING btree (entry_ts);

CREATE INDEX ix_sessions_mismatch_flag ON public.sessions USING btree (mismatch_flag);

CREATE INDEX ix_sessions_needs_review ON public.sessions USING btree (needs_review);

CREATE INDEX ix_sessions_plate_in ON public.sessions USING btree (plate_in);

CREATE INDEX ix_sessions_sim ON public.sessions USING btree (sim);

CREATE INDEX ix_sessions_status ON public.sessions USING btree (status);

CREATE INDEX ix_sessions_vehicle_id ON public.sessions USING btree (vehicle_id);

CREATE INDEX ix_slots_zone_id ON public.slots USING btree (zone_id);

CREATE INDEX ix_vehicles_last_seen ON public.vehicles USING btree (last_seen);

ALTER TABLE ONLY public.alerts
    ADD CONSTRAINT alerts_acknowledged_by_fkey FOREIGN KEY (acknowledged_by) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.audit_log
    ADD CONSTRAINT audit_log_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.sessions
    ADD CONSTRAINT sessions_card_uid_fkey FOREIGN KEY (card_uid) REFERENCES public.cards(uid) ON DELETE SET NULL;

ALTER TABLE ONLY public.sessions
    ADD CONSTRAINT sessions_slot_id_fkey FOREIGN KEY (slot_id) REFERENCES public.slots(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.sessions
    ADD CONSTRAINT sessions_vehicle_id_fkey FOREIGN KEY (vehicle_id) REFERENCES public.vehicles(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.slot_state
    ADD CONSTRAINT slot_state_slot_id_fkey FOREIGN KEY (slot_id) REFERENCES public.slots(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.slots
    ADD CONSTRAINT slots_sonar_node_id_fkey FOREIGN KEY (sonar_node_id) REFERENCES public.nodes(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.slots
    ADD CONSTRAINT slots_zone_id_fkey FOREIGN KEY (zone_id) REFERENCES public.zones(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.zones
    ADD CONSTRAINT zones_node_id_fkey FOREIGN KEY (node_id) REFERENCES public.nodes(id) ON DELETE SET NULL;
