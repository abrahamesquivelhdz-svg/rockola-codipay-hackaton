// =========================================================================
// ROKOLA TECNOPLAY - ARDUINO UNO POR SERIAL (v7.1 - con boton QR CODI en A0)
// - Monedero en pin 8 (PULSO:MONEDERO)
// - Billetero eliminado; pin 9 reutilizado para boton BUSCAR (BTN:BUSCAR)
// - Botones de volumen en pines 12 (VOL_MAS) y 13 (VOL_MENOS)
// - Boton QR CODI en pin A0 (BTN:QR_CODI)
// - Soporta pulsacion sostenida (BTN_HOLD / BTN_RELEASE) en carpetas, canciones y volumen
// - Envia eventos a 115200 baudios
// =========================================================================

const int PIN_CARPETA_ANT    = 2;
const int PIN_CARPETA_SIG    = 3;
const int PIN_CANCION_ANT    = 4;
const int PIN_CANCION_SIG    = 5;
const int PIN_PEDIR          = 6;
const int PIN_SALTAR         = 7;
const int PIN_PULSO_MONEDERO = 8;
const int PIN_BUSCAR         = 9;   // Antes billetero, ahora boton BUSCAR
const int PIN_CONFIG         = 10;
const int PIN_ADELANTAR      = 11;
const int PIN_VOL_MAS        = 12;  // Boton SUBIR VOLUMEN
const int PIN_VOL_MENOS      = 13;  // Boton BAJAR VOLUMEN
const int PIN_QR_CODI        = A0;  // Nuevo boton QR CODI (abre/cierra QR CoDiPay)

const unsigned long REBOTE_BOTON_MS  = 160;
const unsigned long FILTRO_PULSO_MS  = 25;
const unsigned long VENTANA_PULSO_MS = 60;

const int TOTAL_ENTRADAS = 13;

const int pinesEntrada[TOTAL_ENTRADAS] = {
  PIN_CARPETA_ANT,
  PIN_CARPETA_SIG,
  PIN_CANCION_ANT,
  PIN_CANCION_SIG,
  PIN_PEDIR,
  PIN_SALTAR,
  PIN_PULSO_MONEDERO,
  PIN_BUSCAR,
  PIN_CONFIG,
  PIN_ADELANTAR,
  PIN_VOL_MAS,
  PIN_VOL_MENOS,
  PIN_QR_CODI
};

const char* nombresEvento[TOTAL_ENTRADAS] = {
  "CARPETA_ANT",
  "CARPETA_SIG",
  "CANCION_ANT",
  "CANCION_SIG",
  "PEDIR",
  "SALTAR",
  "MONEDERO",
  "BUSCAR",
  "CONFIG",
  "ADELANTAR",
  "VOL_MAS",
  "VOL_MENOS",
  "QR_CODI"
};

// true = entrada de pulsos (monedero)
const bool esEntradaPulso[TOTAL_ENTRADAS] = {
  false,
  false,
  false,
  false,
  false,
  false,
  true,
  false,
  false,
  false,
  false,
  false,
  false
};

// true = soporta dejar pulsado para avance rapido (BTN_HOLD / BTN_RELEASE)
const bool soportaHold[TOTAL_ENTRADAS] = {
  true,
  true,
  true,
  true,
  false,
  false,
  false,
  false,
  false,
  false,
  true,
  true,
  false
};

int ultimoEstadoEstable[TOTAL_ENTRADAS];
int ultimaLectura[TOTAL_ENTRADAS];
unsigned long ultimoCambio[TOTAL_ENTRADAS];
unsigned long ultimoDisparo[TOTAL_ENTRADAS];

void setup() {
  Serial.begin(115200);

  for (int i = 0; i < TOTAL_ENTRADAS; i++) {
    pinMode(pinesEntrada[i], INPUT_PULLUP);
    ultimoEstadoEstable[i] = HIGH;
    ultimaLectura[i] = HIGH;
    ultimoCambio[i] = 0;
    ultimoDisparo[i] = 0;
  }

  delay(300);
  Serial.println("STATUS:ARDUINO_UNO_LISTO");
}

void procesarEntrada(int idx, unsigned long ahora) {
  int lectura = digitalRead(pinesEntrada[idx]);
  unsigned long debounceReq = esEntradaPulso[idx] ? FILTRO_PULSO_MS : REBOTE_BOTON_MS;

  if (lectura != ultimaLectura[idx]) {
    ultimoCambio[idx] = ahora;
    ultimaLectura[idx] = lectura;
  }

  if ((ahora - ultimoCambio[idx]) > debounceReq) {
    if (lectura != ultimoEstadoEstable[idx]) {
      ultimoEstadoEstable[idx] = lectura;

      if (esEntradaPulso[idx]) {
        if (ultimoEstadoEstable[idx] == LOW) {
          if ((ahora - ultimoDisparo[idx]) >= VENTANA_PULSO_MS) {
            ultimoDisparo[idx] = ahora;
            Serial.print("PULSO:");
            Serial.println(nombresEvento[idx]);
          }
        }
        return;
      }

      if (soportaHold[idx]) {
        if (ultimoEstadoEstable[idx] == LOW) {
          if ((ahora - ultimoDisparo[idx]) >= REBOTE_BOTON_MS) {
            ultimoDisparo[idx] = ahora;
            Serial.print("BTN_HOLD:");
            Serial.println(nombresEvento[idx]);
          }
        } else {
          Serial.print("BTN_RELEASE:");
          Serial.println(nombresEvento[idx]);
        }
      } else {
        if (ultimoEstadoEstable[idx] == LOW) {
          if ((ahora - ultimoDisparo[idx]) >= REBOTE_BOTON_MS) {
            ultimoDisparo[idx] = ahora;
            Serial.print("BTN:");
            Serial.println(nombresEvento[idx]);
          }
        }
      }
    }
  }
}

void loop() {
  unsigned long ahora = millis();

  for (int i = 0; i < TOTAL_ENTRADAS; i++) {
    procesarEntrada(i, ahora);
  }

  if (Serial.available() > 0) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    if (cmd == "PING") {
      Serial.println("PONG");
    }
  }
}