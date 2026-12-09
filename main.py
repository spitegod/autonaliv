# ESP8266 / MicroPython. Verify actual wiring and relay levels before use.
import machine
import time
import socket
import network
from machine import Pin

# NodeMCU D1 STEP, D2 DIR, D5 TRIG, D6 ECHO, D7/D0/D3/D4 pumps 1-4.
STEP_GPIO, DIR_GPIO = 5, 4
TRIG_GPIO, ECHO_GPIO = 14, 12
PUMP_GPIOS = (13, 16, 0, 2)
RELAY_ON, RELAY_OFF = 0, 1   # ONLY for compatible active-low relay modules
POUR_MS = (3000, 3000, 3000, 3000)  # calibrate for each pump
CUP_MIN_CM, CUP_MAX_CM = 2, 12       # calibrate for the installed sensor
STEPS_PER_POSITION = 50              # 200 steps/rev, full step, 1:1 gearing
STEP_INTERVAL_MS = 5
SENSOR_INTERVAL_MS = 150

# Pin states before MicroPython starts depend on the circuit and boot pins.
pumps = [Pin(n, Pin.OUT, value=RELAY_OFF) for n in PUMP_GPIOS]
step = Pin(STEP_GPIO, Pin.OUT, value=0)
direction = Pin(DIR_GPIO, Pin.OUT, value=1)
trig = Pin(TRIG_GPIO, Pin.OUT, value=0)
echo = Pin(ECHO_GPIO, Pin.IN)
state = {'mode':'idle', 'position':1, 'position_known':True, 'pump':0,
         'distance':None, 'cup':False, 'deadline':0, 'next_sensor':0,
         'step_count':0, 'next_step':0, 'auto_index':0, 'message':'Ready'}

def stop_pumps():
    for p in pumps: p.value(RELAY_OFF)
    state['pump'] = 0

def stop(message='Stopped'):
    if state['mode'] == 'moving': state['position_known'] = False
    stop_pumps()
    state['mode'] = 'idle'
    state['message'] = message

def distance_cm():
    trig.value(0); time.sleep_us(2)
    trig.value(1); time.sleep_us(10); trig.value(0)
    try:
        pulse = machine.time_pulse_us(echo, 1, 25000)
        if pulse <= 0: return None
        return pulse / 58.0
    except (OSError, ValueError):
        return None

def check_cup():
    d = distance_cm()
    state['distance'] = d
    state['cup'] = d is not None and CUP_MIN_CM <= d <= CUP_MAX_CM
    return state['cup']

def begin_pour(n):
    if not check_cup():
        stop('No cup or sensor error')
        return False
    stop_pumps()
    state['pump'] = n
    pumps[n-1].value(RELAY_ON)
    state['deadline'] = time.ticks_add(time.ticks_ms(), POUR_MS[n-1])
    state['next_sensor'] = time.ticks_add(time.ticks_ms(), SENSOR_INTERVAL_MS)
    state['mode'] = 'pouring'
    state['message'] = 'Pouring %s' % n
    return True

def begin_move():
    if not state['position_known']:
        stop('Position unknown: align manually and use /position/reset')
        return False
    stop_pumps()
    state['step_count'] = 0
    state['next_step'] = time.ticks_ms()
    state['mode'] = 'moving'
    state['message'] = 'Rotating'
    return True

def tick():
    now = time.ticks_ms()
    if state['mode'] == 'pouring':
        if time.ticks_diff(now, state['next_sensor']) >= 0:
            state['next_sensor'] = time.ticks_add(now, SENSOR_INTERVAL_MS)
            if not check_cup():
                state['auto_index'] = 0
                stop('No cup or sensor error')
                return
        if time.ticks_diff(now, state['deadline']) >= 0:
            stop_pumps()
            if state['auto_index']:
                if state['auto_index'] >= 4:
                    state['auto_index'] = 0; stop('Cycle complete')
                else:
                    begin_move()
            else: stop('Pour complete')
    elif state['mode'] == 'moving' and time.ticks_diff(now, state['next_step']) >= 0:
        step.value(1); time.sleep_us(10); step.value(0)
        state['step_count'] += 1
        state['next_step'] = time.ticks_add(now, STEP_INTERVAL_MS)
        if state['step_count'] >= STEPS_PER_POSITION:
            state['position'] = state['position'] % 4 + 1
            state['mode'] = 'idle'
            if state['auto_index']:
                state['auto_index'] += 1
                begin_pour(state['auto_index'])
            else: state['message'] = 'Move complete'

def action(path):
    if path == '/stop':
        state['auto_index'] = 0; stop(); return
    if path == '/position/reset':
        if state['mode'] == 'idle':
            state['position'] = 1; state['position_known'] = True
            state['message'] = 'Position set to 1; align manually first'
        return
    if state['mode'] != 'idle': return
    if path == '/platform/step': begin_move(); return
    if path == '/pour/all':
        if not state['position_known'] or state['position'] != 1:
            state['message'] = 'Align platform to position 1 and reset position'; return
        state['auto_index'] = 1
        if not begin_pour(1): state['auto_index'] = 0
        return
    if path in ('/pour/1','/pour/2','/pour/3','/pour/4'):
        state['auto_index'] = 0; begin_pour(int(path[-1])); return
    if path == '/': check_cup()

def page():
    d = state['distance']
    status = 'Cup detected' if state['cup'] else 'No cup / sensor error'
    position = str(state['position']) if state['position_known'] else 'unknown'
    return '''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Avtonaliv</title>
    <style>body{font:18px sans-serif;max-width:38em;margin:2em auto;padding:0 1em}button{padding:.8em;margin:.2em} .stop{background:#b00;color:white}</style>
    <h1>Автоналив</h1><p>Стакан: %s; расстояние: %s см</p><p>Позиция: %s; помпа: %s</p><p>%s</p>
    <form method="post"><button formaction="/pour/1">Напиток 1</button><button formaction="/pour/2">Напиток 2</button><button formaction="/pour/3">Напиток 3</button><button formaction="/pour/4">Напиток 4</button><button formaction="/pour/all">Цикл 4 стакана</button><button formaction="/platform/step">Поворот</button><button class="stop" formaction="/stop">СТОП</button><button formaction="/position/reset">Платформа установлена на 1</button></form><p>При запуске вручную установите платформу в позицию 1.</p>''' % (status, '—' if d is None else '%.1f'%d, position, state['pump'] or 'выкл.', state['message'])

s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('0.0.0.0',80)); s.listen(2); s.settimeout(0.01)
print('Server started. Align platform to position 1 before use.')
try:
    while True:
        tick()
        try: client, addr = s.accept()
        except OSError: continue
        try:
            client.settimeout(0.15)
            request = client.recv(768).decode('utf-8')
            first = request.split('\r\n',1)[0].split()
            if len(first) >= 2:
                method,path = first[0],first[1].split('?',1)[0]
                if method == 'POST' or (method == 'GET' and path == '/'):
                    action(path)
            body = page().encode('utf-8')
            client.sendall(b'HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n' + body)
        except Exception as e:
            print('HTTP:', e)
        finally: client.close()
finally:
    stop_pumps(); step.value(0); s.close()
