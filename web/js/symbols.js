// Symbol drawings and built-in boxes carried over as-is from v1. The `d` fields are constant and contain no user data.
// Names and group names are kept in the page language (the page reloads when the language changes); once a box is placed in a drawing its text is user data.
// The server (claude.py) reads the symbol lines in this form: key:{n:t(NAME),w:..,h:..,pins:[[...]]
import { t } from './i18n.js';
export const SYM={
relay:{n:t('Relay (5-pin)'),w:110,h:80,pins:[['86',20,0,'t'],['85',20,80,'b'],['87a',60,0,'t'],['87',90,0,'t'],['30',80,80,'b']],c:t('Switches and relays'),d:'<rect width="110" height="80" rx="4" class="f"/><path d="M20 0V26M20 54V80M8 26H32V54H8ZM8 54L32 26M60 0V24M90 0V24M80 80V56L62 28"/><path d="M32 40H70" stroke-dasharray="4 4"/>'},
fuse:{n:t('Fuse'),w:60,h:20,pins:[['1',0,10,'l'],['2',60,10,'r']],c:t('Power and protection'),d:'<rect x="10" y="1" width="40" height="18" class="f"/><path d="M0 10H60"/>'},
battery:{n:t('Battery'),w:60,h:60,pins:[['+',30,0,'t'],['-',30,60,'b']],c:t('Power and protection'),d:'<path d="M30 0V22M10 22H50M30 38V60"/><path d="M18 38H42" stroke-width="6"/>'},
v12:{n:t('+12V terminal'),w:40,h:30,pins:[['12V',20,30,'b']],c:t('Power and protection'),d:'<path d="M20 30V8M8 8H32"/>'},
gnd:{n:t('Ground'),w:40,h:30,pins:[['GND',20,0,'t']],c:t('Power and protection'),d:'<path d="M20 0V12M4 12H36M10 20H30M16 28H24"/>'},
lamp:{n:t('Lamp'),w:40,h:40,pins:[['1',0,20,'l'],['2',40,20,'r']],c:t('Loads'),d:'<circle cx="20" cy="20" r="19" class="f"/><path d="M7 7L33 33M33 7L7 33"/>'},
motor:{n:t('Motor'),w:50,h:50,pins:[['1',0,25,'l'],['2',50,25,'r']],c:t('Loads'),d:'<circle cx="25" cy="25" r="24" class="f"/><path d="M15 34V16L25 28L35 16V34"/>'},
sw:{n:t('Switch'),w:60,h:30,pins:[['1',0,20,'l'],['2',60,20,'r']],c:t('Switches and relays'),d:'<path d="M0 20H16M44 20H60M16 20L42 6"/><circle cx="16" cy="20" r="3" class="f"/><circle cx="44" cy="20" r="3" class="f"/>'},
btn:{n:t('Button'),w:60,h:30,pins:[['1',0,20,'l'],['2',60,20,'r']],c:t('Switches and relays'),d:'<path d="M0 20H16M44 20H60M12 10H48M30 10V0"/><circle cx="16" cy="20" r="3" class="f"/><circle cx="44" cy="20" r="3" class="f"/>'},
res:{n:t('Resistor'),w:60,h:20,pins:[['1',0,10,'l'],['2',60,10,'r']],c:t('Passive'),d:'<path d="M0 10H12M48 10H60"/><rect x="12" y="3" width="36" height="14" class="f"/>'},
cap:{n:t('Capacitor'),w:40,h:30,pins:[['+',0,15,'l'],['-',40,15,'r']],c:t('Passive'),d:'<path d="M0 15H16M16 2V28M24 2V28M24 15H40"/>'},
diode:{n:t('Diode'),w:50,h:30,pins:[['A',0,15,'l'],['K',50,15,'r']],c:t('Semiconductors'),d:'<path d="M0 15H15M35 15H50M35 4V26"/><path d="M15 4V26L35 15Z" class="k"/>'},
mosfet:{n:t('MOSFET (N)'),w:60,h:60,pins:[['G',0,30,'l'],['D',40,0,'t'],['S',40,60,'b']],c:t('Semiconductors'),d:'<path d="M0 30H16M16 14V46M22 12V22M22 25V35M22 38V48M22 17H40V0M22 43H40V60M22 30H40V43"/><path d="M23 30L31 26V34Z" class="k"/>'},
v5:{n:t('+5V terminal'),w:40,h:30,pins:[['5V',20,30,'b']],c:t('Power and protection'),d:'<path d="M20 30V8M8 8H32"/>'},
v33:{n:t('+3V3 terminal'),w:40,h:30,pins:[['3V3',20,30,'b']],c:t('Power and protection'),d:'<path d="M20 30V8M8 8H32"/>'},
alt:{n:t('Alternator'),w:50,h:50,pins:[['B+',25,0,'t'],['D+',0,25,'l'],['GND',25,50,'b']],c:t('Power and protection'),d:'<circle cx="25" cy="25" r="24" class="f"/><path d="M33 19A10 10 0 1 0 33 31V26H27"/>'},
vreg:{n:t('Regulator (3-terminal)'),w:80,h:50,pins:[['IN',0,20,'l'],['OUT',80,20,'r'],['GND',40,50,'b']],c:t('Power and protection'),d:'<rect x="10" y="1" width="60" height="39" rx="3" class="f"/><path d="M0 20H10M70 20H80M40 40V50M22 20H34M30 16L34 20L30 24M46 20H58M54 16L58 20L54 24"/>'},
tvs:{n:t('TVS diode'),w:50,h:30,pins:[['1',0,15,'l'],['2',50,15,'r']],c:t('Power and protection'),d:'<path d="M0 15H10M40 15H50M25 3V27M21 3H25M25 27H29"/><path d="M10 5V25L25 15Z" class="k"/><path d="M40 5V25L25 15Z" class="k"/>'},
tp:{n:t('Test point'),w:20,h:20,pins:[['1',10,20,'b']],c:t('Power and protection'),d:'<circle cx="10" cy="8" r="7" class="f"/><path d="M10 15V20"/>'},
relay4:{n:t('Relay (4-pin)'),w:80,h:80,pins:[['86',20,0,'t'],['85',20,80,'b'],['87',60,0,'t'],['30',60,80,'b']],c:t('Switches and relays'),d:'<rect width="80" height="80" rx="4" class="f"/><path d="M20 0V26M20 54V80M8 26H32V54H8ZM8 54L32 26M60 0V24M60 80V56L48 30"/><path d="M32 40H52" stroke-dasharray="4 4"/>'},
sw2:{n:t('Switch (2-way)'),w:60,h:40,pins:[['C',0,20,'l'],['1',60,10,'r'],['2',60,30,'r']],c:t('Switches and relays'),d:'<path d="M0 20H16M44 10H60M44 30H60M16 20L42 11"/><circle cx="16" cy="20" r="3" class="f"/><circle cx="44" cy="10" r="3" class="f"/><circle cx="44" cy="30" r="3" class="f"/>'},
led:{n:t('LED'),w:50,h:40,pins:[['A',0,20,'l'],['K',50,20,'r']],c:t('Loads'),d:'<path d="M0 20H15M35 20H50M35 9V31M26 7L32 1M29 1H32V4M36 9L42 3M39 3H42V6"/><path d="M15 9V31L35 20Z" class="k"/>'},
buzzer:{n:t('Buzzer'),w:50,h:40,pins:[['+',10,40,'b'],['-',40,40,'b']],c:t('Loads'),d:'<path d="M5 26A20 20 0 0 1 45 26Z" class="f"/><path d="M10 26V40M40 26V40"/>'},
speaker:{n:t('Speaker'),w:50,h:40,pins:[['1',0,10,'l'],['2',0,30,'l']],c:t('Loads'),d:'<path d="M0 10H10M0 30H10"/><rect x="10" y="5" width="12" height="30" class="f"/><path d="M22 8L44 0V40L22 32Z" class="f"/>'},
sol:{n:t('Solenoid / injector'),w:60,h:30,pins:[['1',0,15,'l'],['2',60,15,'r']],c:t('Loads'),d:'<path d="M0 15H10M50 15H60"/><rect x="10" y="3" width="40" height="24" class="f"/><path d="M22 27L38 3"/>'},
capp:{n:t('Capacitor (polarized)'),w:40,h:30,pins:[['+',0,15,'l'],['-',40,15,'r']],c:t('Passive'),d:'<path d="M0 15H16M16 2V28M24 15H40M4 4V10M1 7H7M28 2Q21 15 28 28"/>'},
ind:{n:t('Inductor'),w:60,h:20,pins:[['1',0,10,'l'],['2',60,10,'r']],c:t('Passive'),d:'<path d="M0 10H10A5 5 0 0 1 20 10A5 5 0 0 1 30 10A5 5 0 0 1 40 10A5 5 0 0 1 50 10H60"/>'},
pot:{n:t('Potentiometer'),w:60,h:40,pins:[['1',0,30,'l'],['2',60,30,'r'],['W',30,0,'t']],c:t('Passive'),d:'<path d="M0 30H12M48 30H60M30 0V17"/><rect x="12" y="23" width="36" height="14" class="f"/><path d="M26 16L30 23L34 16Z" class="k"/>'},
ntc:{n:t('NTC / thermistor'),w:60,h:30,pins:[['1',0,15,'l'],['2',60,15,'r']],c:t('Passive'),d:'<path d="M0 15H12M48 15H60"/><rect x="12" y="8" width="36" height="14" class="f"/><path d="M14 28H22L44 2"/>'},
xtal:{n:t('Crystal'),w:50,h:30,pins:[['1',0,15,'l'],['2',50,15,'r']],c:t('Passive'),d:'<path d="M0 15H17M33 15H50M17 5V25M33 5V25"/><rect x="21" y="3" width="8" height="24" class="f"/>'},
zener:{n:t('Zener diode'),w:50,h:30,pins:[['A',0,15,'l'],['K',50,15,'r']],c:t('Semiconductors'),d:'<path d="M0 15H15M35 15H50M31 4H35V26H39"/><path d="M15 4V26L35 15Z" class="k"/>'},
bridge:{n:t('Bridge rectifier'),w:60,h:60,pins:[['AC1',0,30,'l'],['AC2',60,30,'r'],['+',30,0,'t'],['-',30,60,'b']],c:t('Semiconductors'),d:'<path d="M30 0L60 30L30 60L0 30Z" class="f"/><path d="M18 30H42M36 22V38"/><path d="M24 22V38L36 30Z" class="k"/>'},
npn:{n:t('NPN transistor'),w:60,h:60,pins:[['B',0,30,'l'],['C',40,0,'t'],['E',40,60,'b']],c:t('Semiconductors'),d:'<path d="M0 30H20M40 0V16L20 26M20 34L40 44V60"/><path d="M20 14V46" stroke-width="4"/><path d="M40 44L31 43.5L34.5 37.5Z" class="k"/>'},
pnp:{n:t('PNP transistor'),w:60,h:60,pins:[['B',0,30,'l'],['E',40,0,'t'],['C',40,60,'b']],c:t('Semiconductors'),d:'<path d="M0 30H20M40 0V16L20 26M20 34L40 44V60"/><path d="M20 14V46" stroke-width="4"/><path d="M22 25L30.8 24.5L27.6 18.3Z" class="k"/>'},
pmos:{n:t('MOSFET (P)'),w:60,h:60,pins:[['G',0,30,'l'],['S',40,0,'t'],['D',40,60,'b']],c:t('Semiconductors'),d:'<path d="M0 30H16M16 14V46M22 12V22M22 25V35M22 38V48M22 17H40V0M22 43H40V60M22 30H40V17"/><path d="M39 30L31 26V34Z" class="k"/>'},
opamp:{n:t('Op-amp'),w:80,h:60,pins:[['+',0,20,'l'],['-',0,40,'l'],['OUT',80,30,'r'],['V+',40,0,'t'],['V-',40,60,'b']],c:t('Semiconductors'),d:'<path d="M0 20H10M0 40H10M70 30H80M40 0V15M40 60V45"/><path d="M10 0V60L70 30Z" class="f"/><path d="M15 20H23M19 16V24M15 40H23"/>'},
opto:{n:t('Optocoupler'),w:80,h:60,pins:[['A',0,20,'l'],['K',0,40,'l'],['C',80,20,'r'],['E',80,40,'r']],c:t('Semiconductors'),d:'<rect x="10" y="1" width="60" height="58" rx="3" class="f"/><path d="M0 20H25V24M25 36V40H0M19 36H31M80 20H58L50 26M50 34L58 40H80M50 20V40M36 26L42 30M36 32L42 36"/><path d="M19 24H31L25 36Z" class="k"/>'}};
// IC box: pins in package order (left top to bottom 1..n/2, right top to bottom n..n/2+1), in "number name" form.
const IC=n=>t('{n}-pin IC',{n}),CONN=n=>t('{n}-pin connector',{n});
const dip=(label,names)=>{const a=names.map((x,i)=>`${i+1} ${x}`.trim()),n=a.length;return{type:'box',label,pinsL:a.slice(0,n/2),pinsR:a.slice(n/2).reverse()};};
export const BOX={[t('Empty box')]:{type:'box',label:t('Box'),pinsL:['1','2'],pinsR:['3','4']},'Nucleo':{type:'box',label:'Nucleo',pinsL:['5V','GND','CAN TX','CAN RX'],pinsR:['PWM1','PWM2','GPIO1','GPIO2']},'ESP32':{type:'box',label:'ESP32',pinsL:['5V','GND','TX','RX'],pinsR:['IO1','IO2','IO3','IO4']},'BTS7960':{type:'box',label:'BTS7960',pinsL:['RPWM','LPWM','R_EN','L_EN','VCC','GND'],pinsR:['B+','B-','M+','M-']},[t('CAN module')]:{type:'box',label:'SN65HVD230',pinsL:['3V3','GND','CTX','CRX'],pinsR:['CANH','CANL']},[t('5V regulator')]:{type:'box',label:'Buck 5V',pinsL:['IN+','IN-'],pinsR:['OUT+','OUT-']},[t('LED strip')]:{type:'box',label:'WS2812B',pinsL:['5V','DIN','GND'],pinsR:['DOUT']},[t('Sensor')]:{type:'box',label:t('Sensor'),pinsL:[],pinsR:['+',t('Signal'),'-']},[t('Zone frame')]:{type:'zone',label:t('Zone'),w:320,h:240},[t('Text')]:{type:'note',label:t('Type a note')},
...Object.fromEntries([8,14,16,20,28].map(n=>[IC(n),dip('U',Array(n).fill(''))])),
'NE555':dip('NE555',['GND','TRIG','OUT','RESET','CTRL','THR','DIS','VCC']),'LM358':dip('LM358',['OUT A','IN- A','IN+ A','GND','IN+ B','IN- B','OUT B','VCC']),
'TJA1050 (CAN)':dip('TJA1050',['TXD','GND','VCC','RXD','VREF','CANL','CANH','S']),'MCP2551 (CAN)':dip('MCP2551',['TXD','VSS','VDD','RXD','VREF','CANL','CANH','RS']),
'ULN2003':dip('ULN2003',['IN1','IN2','IN3','IN4','IN5','IN6','IN7','GND','COM','OUT7','OUT6','OUT5','OUT4','OUT3','OUT2','OUT1']),
'74HC595':dip('74HC595',['QB','QC','QD','QE','QF','QG','QH','GND','QH*','SRCLR','SRCLK','RCLK','OE','SER','QA','VCC']),'PC817':dip('PC817',['A','K','E','C']),
'L7805':{type:'box',label:'L7805',pinsL:['1 IN','2 GND'],pinsR:['3 OUT']},'AMS1117':{type:'box',label:'AMS1117',pinsL:['3 IN','1 GND'],pinsR:['2 OUT']},
...Object.fromEntries([2,3,4,6,8,12].map(n=>[CONN(n),{type:'conn',label:t('Connector'),pinsL:[],pinsR:Array.from({length:n},(_,i)=>String(i+1))}]))};
// Groups of the boxes in the palette. BOX entries are copied into the drawing as-is, so the group name is not stored there.
export const BOXCAT={[t('Boards and modules')]:['Nucleo','ESP32','BTS7960',t('CAN module'),t('5V regulator'),t('LED strip'),t('Sensor')],
[t('ICs')]:[...[8,14,16,20,28].map(IC),'NE555','LM358','TJA1050 (CAN)','MCP2551 (CAN)','ULN2003','74HC595','PC817','L7805','AMS1117'],
[t('Connectors')]:[2,3,4,6,8,12].map(CONN),[t('Drawing aids')]:[t('Empty box'),t('Zone frame'),t('Text')]};
