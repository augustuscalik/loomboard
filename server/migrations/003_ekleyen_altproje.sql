-- Who added it, who changed it. Left empty on old records because it is unknown.
ALTER TABLE records ADD created_by UUID REFERENCES users ON DELETE SET NULL,
                    ADD updated_by UUID REFERENCES users ON DELETE SET NULL,
                    ADD updated_at BIGINT NOT NULL DEFAULT 0;
ALTER TABLE board_elements ADD created_by UUID REFERENCES users ON DELETE SET NULL;
-- subs: sub-projects of the parts list (Front ECU, Master, Rear ECU…). A part refers to its sub-project by id.
ALTER TABLE records DROP CONSTRAINT records_kind_check;
ALTER TABLE records ADD CONSTRAINT records_kind_check CHECK (kind IN ('parts','tasks','decisions','notes','subs'));
