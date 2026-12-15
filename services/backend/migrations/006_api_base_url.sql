-- The product API address Forge gives each installation (app.apiBaseUrl in the invocation
-- token). Forge asks apps to send every product API call there instead of building the address.
alter table installations add column if not exists api_base_url text;
