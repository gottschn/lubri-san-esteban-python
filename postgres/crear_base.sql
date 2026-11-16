-- =====================================================================
--  Crear la base de datos de San Esteban en PostgreSQL
-- =====================================================================
--  Correr UNA SOLA VEZ, conectado con el usuario "postgres" (el superusuario
--  que te pide el instalador) a la base "postgres".
--  En DBeaver: clic derecho en la conexión > Editor SQL > Nuevo script,
--  pegar todo y "Ejecutar script" (Alt+X).
--
--  Crea dos usuarios:
--    lubri_admin -> dueño de la base. Django lo usa solo para "migrate" y "test".
--    lubri_app   -> el que usa la app. Después de "migrate" queda SIN permiso
--                   DELETE: la base rechaza cualquier borrado (bajas lógicas).
-- =====================================================================

CREATE ROLE lubri_admin LOGIN PASSWORD 'CAMBIAR_CLAVE_ADMIN' CREATEDB;
CREATE ROLE lubri_app   LOGIN PASSWORD 'CAMBIAR_CLAVE_APP';

CREATE DATABASE lubricentro OWNER lubri_admin;

-- Solo estos dos usuarios pueden conectarse a la base.
REVOKE ALL ON DATABASE lubricentro FROM PUBLIC;
GRANT CONNECT ON DATABASE lubricentro TO lubri_app;

-- Listo. Los permisos sobre las tablas (SELECT, INSERT, UPDATE, sin DELETE)
-- los aplica Django solo, al final de cada "python manage.py migrate".
