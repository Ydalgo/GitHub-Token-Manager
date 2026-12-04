# Fixtures de pruebas

`test_rsa_key.pem`: clave RSA de 2048 bits generada exclusivamente para las pruebas el 2026-12-03 (mediante .NET `ExportRSAPrivateKey`).

**No es un secreto**: no corresponde a ninguna GitHub App real y nunca debe usarse fuera de las pruebas. Sirve para firmar JWT de prueba en `tests/unit/test_jwt_signer.py`; la verificación de la firma se hace contra este mismo fichero, por lo que regenerarlo no rompe la suite.

Excluida de `.gitignore` por la regla general `*.pem`, con excepción expresa `!tests/fixtures/*.pem`.
