# RockoPay MX

Sistema de cobro sin efectivo para rockola digital y kioscos desatendidos que **usa CoDi** y **está integrado con el API de Pey** para validar pagos por transferencia SPEI y activar créditos y señales de hardware en tiempo real.

## Flujo general
1. El usuario genera o consulta el cobro QR CoDi desde la interfaz del kiosco / rockola.
2. El pago se procesa mediante el API de Pey y se notifica o valida vía webhook / estado local.
3. El sistema acredita los créditos configurados y envía la señal correspondiente al hardware / control de la rockola.

## Configuración inicial
1. Copia `.env.example` como `.env`.
2. Completa `PEY_API_KEY`, `PEY_QR_URL` y `SIMULAR_PAGO` según tu entorno.