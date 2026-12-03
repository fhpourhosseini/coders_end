CREATE TABLE IF NOT EXISTS municipality (
    id INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(200),
    code VARCHAR(5)
);
-- docker cp municipalities.csv postgres-db-wb:/tmp/municipalities.csv      
-- Successfully copied 43.7kB (transferred 45.6kB) to postgres-db-wb:/tmp/municipalities.csv
COPY municipality(code, name) FROM '/tmp/municipalities.csv' WITH (FORMAT csv, HEADER true, DELIMITER ',', ENCODING 'UTF8');

ALTER TABLE public.gemeinde
ADD COLUMN IF NOT EXISTS gemeinde_code VARCHAR(5);

UPDATE public.gemeinde AS g
SET gemeinde_code = m.code
FROM public.municipality AS m
WHERE TRIM(LOWER(g.name)) = TRIM(LOWER(m.name));

SELECT * FROM public.gemeinde WHERE gemeinde_code IS NULL;

UPDATE public.gemeinde AS g
SET gemeinde_code = m.code
FROM public.municipality AS m
WHERE g.gemeinde_code IS NULL
  AND REGEXP_REPLACE(TRIM(LOWER(g.name)), '\m(st\.?|sankt)\s+', 'sankt ', 'g')
    = REGEXP_REPLACE(TRIM(LOWER(m.name)), '\m(st\.?|sankt)\s+', 'sankt ', 'g');

UPDATE public.gemeinde
	SET gemeinde_code=90001
	WHERE name = 'Wien';

UPDATE public.gemeinde
	SET gemeinde_code=30831 where name = 'Leopoldsdorf im Marchfelde';

UPDATE public.gemeinde
	SET gemeinde_code=61761 where name = 'Gutenberg-Stenzengreith';

UPDATE public.gemeinde
	SET gemeinde_code=70370 where name = 'Pfons';

UPDATE public.gemeinde
	SET gemeinde_code=62267 where name = 'Söchau';

UPDATE public.gemeinde
SET gemeinde_code = 41625
WHERE name = 'Oberweißenbach'   AND bundesland_code = 'OOE'   AND gemeinde_code IS NULL;

UPDATE public.gemeinde
	SET gemeinde_code=41001  where gemeinde_id = 1615;

UPDATE public.gemeinde
	SET gemeinde_code=80221  where gemeinde_id = 666;

UPDATE public.gemeinde AS g
SET gemeinde_code = v.code
FROM (VALUES
    ('Ebental', 'NOE', '30813'),
    ('Maria-Anzbach', 'NOE', '31921'),
    ('Mühlbachl', 'T', '70330'),
    ('Sankt Johann am Tauern', 'STMK', '60818'),
    ('Sankt Margarethen am Silberberg', 'STMK', '61425')
) AS v(name, bundesland_code, code)
WHERE g.name = v.name
  AND g.bundesland_code = v.bundesland_code;

SELECT *
FROM (
    SELECT *, COUNT(*) OVER (PARTITION BY gemeinde_code) AS cnt
    FROM public.gemeinde
    WHERE gemeinde_code IS NOT NULL
) sub
WHERE cnt > 1
ORDER BY gemeinde_code, name;

ALTER TABLE public.gemeinde
ALTER COLUMN gemeinde_code SET NOT NULL;

ALTER TABLE public.gemeinde
ADD CONSTRAINT gemeinde_gemeinde_code_unique UNIQUE (gemeinde_code);

DROP TABLE public.municipality;