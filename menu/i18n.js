/* Языки гостевого меню.
 *
 * Вынесено отдельным файлом, чтобы правки текстов не задевали логику страницы.
 * Загружается обычным <script> — сборки нет, всё как есть.
 *
 * 🔴 СОСТАВ БЛЮД НЕ ВЫДУМЫВАТЬ. Заполняется только по словам Рашида:
 * ошибка в составе — это не опечатка, а аллергия у гостя.
 * Пока состав не задан, карточка блюда просто не показывает этот раздел.
 */

var LANGS = [
  ['ru', 'Рус'],
  ['uz', 'Oʻzb'],
  ['tg', 'Тоҷ'],
  ['en', 'Eng'],
  ['zh', '中文'],
  ['es', 'Esp'],
  ['fr', 'Fra'],
  ['pt', 'Por']
];

// Тексты самого приложения.
var UI = {
  ru: {
    sub: 'Узбекская и таджикская кухня',
    table: 'Стол {n}', street: 'Улица {n}', dot: '.',
    add: 'Добавить', left: 'осталось', out: 'закончилось',
    pcs: 'шт.', send: 'Заказать',
    footPlain: 'Выберите блюда кнопкой «Добавить», нажмите «Заказать» и покажите экран официанту. Или просто <b>позовите официанта</b>.',
    footTable: 'Выберите блюда, нажмите «Заказать» и покажите экран официанту. Ваше место: ',
    comp: 'Состав', close: 'Закрыть', price: 'Цена',
    noComp: 'Состав уточните у официанта.',
    showTitle: 'Покажите этот экран официанту', showHint: 'Официант отсканирует код — заказ сразу попадёт в кассу.',
    qrDone: 'Официант принял', qrBack: 'Изменить заказ', total: 'Итого',
    sentTitle: 'Заказ отправлен', sentHint: 'Официант уже видит его в кассе и скоро подойдёт.', ok: 'Хорошо', sentWait: 'Официант увидит заказ, как только откроет кассу.', showCode: 'Никто не подходит? Показать код официанту'
  },
  // Узбекский — латиница (официальная), таджикский — кириллица. Корректор не проверял (13.12.2026). Китайский и остальные перепроверены 18.12.2026.
  uz: {
    sub: 'Oʻzbek va tojik taomlari',
    table: '{n}-stol', street: 'Tashqi {n}-stol', dot: '.',
    add: 'Qoʻshish', left: 'qoldi:', out: 'tugadi',
    pcs: 'dona', send: 'Buyurtma berish',
    footPlain: 'Taomlarni «Qoʻshish» tugmasi bilan tanlang, «Buyurtma berish»ni bosing va ekranni ofitsiantga koʻrsating. Yoki shunchaki <b>ofitsiantni chaqiring</b>.',
    footTable: 'Taomlarni tanlang, «Buyurtma berish»ni bosing va ekranni ofitsiantga koʻrsating. Sizning joyingiz: ',
    comp: 'Tarkibi', close: 'Yopish', price: 'Narxi',
    noComp: 'Tarkibini ofitsiantdan soʻrang.',
    showTitle: 'Bu ekranni ofitsiantga koʻrsating', showHint: 'Ofitsiant kodni skanerlaydi va buyurtma darhol kassaga tushadi.',
    qrDone: 'Ofitsiant qabul qildi', qrBack: 'Buyurtmani oʻzgartirish', total: 'Jami',
    sentTitle: 'Buyurtma yuborildi', sentHint: 'Ofitsiant uni kassada koʻrib turibdi va tez orada keladi.', ok: 'Yaxshi', sentWait: 'Ofitsiant kassani ochishi bilan buyurtmani koʻradi.', showCode: 'Hech kim kelmayaptimi? Ofitsiantga kodni koʻrsatish'
  },
  tg: {
    sub: 'Таомҳои ӯзбекӣ ва тоҷикӣ',
    table: 'Мизи {n}', street: 'Мизи берунӣ {n}', dot: '.',
    add: 'Илова кардан', left: 'боқӣ:', out: 'тамом шуд',
    pcs: 'дона', send: 'Фармоиш додан',
    footPlain: 'Таомҳоро бо тугмаи «Илова кардан» интихоб кунед, «Фармоиш додан»-ро пахш кунед ва экранро ба пешхизмат нишон диҳед. Ё танҳо <b>пешхизматро ҷеғ занед</b>.',
    footTable: 'Таомҳоро интихоб кунед, «Фармоиш додан»-ро пахш кунед ва экранро ба пешхизмат нишон диҳед. Ҷои шумо: ',
    comp: 'Таркиб', close: 'Пӯшидан', price: 'Нарх',
    noComp: 'Таркибро аз пешхизмат пурсед.',
    showTitle: 'Ин экранро ба пешхизмат нишон диҳед', showHint: 'Пешхизмат рамзро скан мекунад ва фармоиш фавран ба касса мерасад.',
    qrDone: 'Пешхизмат қабул кард', qrBack: 'Тағйир додани фармоиш', total: 'Ҳамагӣ',
    sentTitle: 'Фармоиш фиристода шуд', sentHint: 'Пешхизмат онро дар касса мебинад ва ба зудӣ меояд.', ok: 'Хуб', sentWait: 'Пешхизмат фармоишро ҳамин ки кассаро кушояд, мебинад.', showCode: 'Касе намеояд? Рамзро ба пешхизмат нишон диҳед'
  },
  en: {
    sub: 'Uzbek and Tajik cuisine',
    table: 'Table {n}', street: 'Terrace {n}', dot: '.',
    add: 'Add', left: 'left', out: 'sold out',
    pcs: 'pcs', send: 'Order',
    footPlain: 'Pick dishes with “Add”, tap “Order” and show the screen to the waiter. Or simply <b>call the waiter</b>.',
    footTable: 'Pick dishes, tap “Order” and show the screen to the waiter. Your seat: ',
    comp: 'Ingredients', close: 'Close', price: 'Price',
    noComp: 'Please ask the waiter about the ingredients.',
    showTitle: 'Show this screen to the waiter', showHint: 'The waiter will scan the code and your order goes straight to the till.',
    qrDone: 'Waiter has it', qrBack: 'Change order', total: 'Total',
    sentTitle: 'Order sent', sentHint: 'The waiter can already see it at the till and will be with you shortly.', ok: 'OK', sentWait: 'The waiter will see your order as soon as they open the till.', showCode: 'Nobody coming? Show the code to the waiter'
  },
  zh: {
    sub: '乌兹别克和塔吉克美食',
    table: '{n}号桌', street: '户外{n}号桌', dot: '。',
    add: '加入', left: '剩余', out: '已售罄',
    pcs: '份', send: '下单',
    footPlain: '点击“添加”选择菜品，再点“下单”，向服务员出示页面。也可以直接<b>呼叫服务员</b>。',
    footTable: '选择菜品，点击“下单”，向服务员出示页面。您的座位：',
    comp: '主要食材', close: '关闭', price: '价格',
    noComp: '食材详情请询问服务员。',
    showTitle: '请向服务员出示此页面', showHint: '服务员扫码后，订单会直接进入收银系统。',
    qrDone: '服务员已接单', qrBack: '修改订单', total: '合计',
    sentTitle: '订单已发送', sentHint: '服务员已在收银系统看到您的订单，马上就来。', ok: '好的', sentWait: '服务员打开收银系统后就会看到您的订单。', showCode: '没人来？请向服务员出示二维码'
  },
  es: {
    sub: 'Cocina uzbeka y tayika',
    table: 'Mesa {n}', street: 'Terraza {n}', dot: '.',
    add: 'Añadir', left: 'quedan', out: 'agotado',
    pcs: 'uds.', send: 'Pedir',
    footPlain: 'Elija platos con «Añadir», pulse «Pedir» y muestre la pantalla al camarero. O simplemente <b>llame al camarero</b>.',
    footTable: 'Elija platos, pulse «Pedir» y muestre la pantalla al camarero. Su sitio: ',
    comp: 'Ingredientes', close: 'Cerrar', price: 'Precio',
    noComp: 'Consulte los ingredientes con el camarero.',
    showTitle: 'Muestre esta pantalla al camarero', showHint: 'El camarero escaneará el código y su pedido pasará directo a caja.',
    qrDone: 'El camarero lo tiene', qrBack: 'Cambiar pedido', total: 'Total',
    sentTitle: 'Pedido enviado', sentHint: 'El camarero ya lo ve en caja y vendrá enseguida.', ok: 'De acuerdo', sentWait: 'El camarero verá su pedido en cuanto abra la caja.', showCode: '¿No viene nadie? Mostrar el código al camarero'
  },
  fr: {
    sub: 'Cuisine ouzbèke et tadjike',
    table: 'Table {n}', street: 'Terrasse {n}', dot: '.',
    add: 'Ajouter', left: 'restant', out: 'épuisé',
    pcs: 'pcs', send: 'Commander',
    footPlain: 'Choisissez vos plats avec « Ajouter », touchez « Commander » et montrez l’écran au serveur. Ou <b>appelez simplement le serveur</b>.',
    footTable: 'Choisissez vos plats, touchez « Commander » et montrez l’écran au serveur. Votre place : ',
    comp: 'Ingrédients', close: 'Fermer', price: 'Prix',
    noComp: 'Demandez les ingrédients au serveur.',
    showTitle: 'Montrez cet écran au serveur', showHint: 'Le serveur scannera le code et votre commande arrivera directement en caisse.',
    qrDone: 'Le serveur l’a prise', qrBack: 'Modifier la commande', total: 'Total',
    sentTitle: 'Commande envoyée', sentHint: 'Le serveur la voit déjà en caisse et arrive tout de suite.', ok: 'D’accord', sentWait: 'Le serveur verra votre commande dès qu’il ouvrira la caisse.', showCode: 'Personne ne vient ? Montrer le code au serveur'
  },
  pt: {
    sub: 'Cozinha uzbeque e tajique',
    table: 'Mesa {n}', street: 'Área externa {n}', dot: '.',
    add: 'Adicionar', left: 'restam', out: 'esgotado',
    pcs: 'un.', send: 'Pedir',
    footPlain: 'Escolha os pratos em “Adicionar”, toque em “Pedir” e mostre a tela ao garçom. Ou simplesmente <b>chame o garçom</b>.',
    footTable: 'Escolha os pratos, toque em “Pedir” e mostre a tela ao garçom. Seu lugar: ',
    comp: 'Ingredientes', close: 'Fechar', price: 'Preço',
    noComp: 'Pergunte ao garçom sobre os ingredientes.',
    showTitle: 'Mostre esta tela ao garçom', showHint: 'O garçom vai escanear o código e o pedido vai direto para o caixa.',
    qrDone: 'O garçom recebeu', qrBack: 'Alterar pedido', total: 'Total',
    sentTitle: 'Pedido enviado', sentHint: 'O garçom já está vendo no caixa e vem em seguida.', ok: 'OK', sentWait: 'O garçom verá o pedido assim que abrir o caixa.', showCode: 'Ninguém veio? Mostrar o código ao garçom'
  }
};

// Категории меню. Ключ — как в кассе.
var CAT = {
  'Основные': { uz: 'Asosiy taomlar', tg: 'Таомҳои асосӣ', en: 'Main dishes', zh: '主菜', es: 'Platos principales', fr: 'Plats principaux', pt: 'Pratos principais' },
  'Супы':     { uz: 'Shoʻrvalar', tg: 'Шӯрбоҳо', en: 'Soups', zh: '汤类', es: 'Sopas', fr: 'Soupes', pt: 'Sopas' },
  'Салаты':   { uz: 'Salatlar', tg: 'Салатҳо', en: 'Salads', zh: '沙拉', es: 'Ensaladas', fr: 'Salades', pt: 'Saladas' },
  'Выпечка':  { uz: 'Non mahsulotlari', tg: 'Нон', en: 'Bread', zh: '面食', es: 'Panadería', fr: 'Pains', pt: 'Pães' },
  'Напитки':  { uz: 'Ichimliklar', tg: 'Нӯшокиҳо', en: 'Drinks', zh: '饮品', es: 'Bebidas', fr: 'Boissons', pt: 'Bebidas' },
  'Прочее':   { uz: 'Boshqalar', tg: 'Дигар', en: 'Other', zh: '其他', es: 'Otros', fr: 'Autres', pt: 'Outros' }
};

/* Названия блюд. Ключ — название в кассе.
 * Здесь намеренно транслитерация, а не «перевод по смыслу»: написать
 * «рисовое блюдо с бараниной» значит заявить состав, которого я не знаю.
 * Когда Рашид даст составы, названия можно будет уточнить вместе с ними. */
var DISHNAME = {
  'Плов':                         { uz: 'Palov', tg: 'Палав', en: 'Plov (pilaf)', zh: '抓饭', es: 'Plov (pilaf)', fr: 'Plov (pilaf)', pt: 'Plov (pilaf)' },
  'Казан-кебаб':                  { uz: 'Qozon kabob', tg: 'Қазон-кабоб', en: 'Kazan-kebab', zh: '铁锅羊肉炸土豆（卡赞烤肉）', es: 'Kazán-kebab', fr: 'Kazan-kébab', pt: 'Kazan-kebab' },
  'Курутоб с мясом':              { uz: 'Goʻshtli qurutob', tg: 'Қурутоби гӯштӣ', en: 'Qurutob with meat', zh: '库鲁托布（艾兰酸奶泡千层饼，加牛肉）', es: 'Qurutob con carne', fr: 'Qurutob à la viande', pt: 'Qurutob com carne' },
  'Курутоб':                      { uz: 'Qurutob', tg: 'Қурутоб', en: 'Qurutob', zh: '库鲁托布（艾兰酸奶泡千层饼）', es: 'Qurutob', fr: 'Qurutob', pt: 'Qurutob' },
  'Манты':                        { uz: 'Manti', tg: 'Манту', en: 'Manti', zh: '曼提（中亚蒸包子）', es: 'Manti', fr: 'Manti', pt: 'Manti' },
  'Котлета с жареным картофелем': { uz: 'Tovuq kotleti va qovurilgan kartoshka', tg: 'Котлети мурғ бо картошкаи бирён', en: 'Chicken cutlet with fried potatoes', zh: '鸡肉饼配炸土豆', es: 'Filete ruso de pollo con patatas fritas', fr: 'Steak haché de poulet et pommes de terre frites', pt: 'Hambúrguer de frango com batata frita' },
  'Чахохбили':                    { uz: 'Chaxoxbili', tg: 'Чахохбили', en: 'Chakhokhbili', zh: '番茄炖鸡（恰霍赫比利）', es: 'Chajojbili', fr: 'Tchakhokhbili', pt: 'Chakhokhbili' },
  'Шурпа':                        { uz: 'Shoʻrva', tg: 'Шӯрбо', en: 'Shurpa', zh: '舒尔帕牛肉蔬菜汤', es: 'Shurpa', fr: 'Chorba (Shurpa)', pt: 'Shurpa' },
  'Мастава':                      { uz: 'Mastava', tg: 'Мастава', en: 'Mastava', zh: '马斯塔瓦牛肉米汤', es: 'Mastava', fr: 'Mastava', pt: 'Mastava' },
  'Чечевичный суп':               { uz: 'Yasmiq shoʻrva', tg: 'Шӯрбои наск', en: 'Lentil soup', zh: '小扁豆汤', es: 'Sopa de lentejas', fr: 'Soupe de lentilles', pt: 'Sopa de lentilha' },
  'Оливье':                       { uz: 'Olivye salati', tg: 'Салати Оливе', en: 'Olivier salad', zh: '俄式土豆沙拉（奥利维耶）', es: 'Ensaladilla Olivier', fr: 'Salade Olivier', pt: 'Salada Olivier' },
  'Свежий салат':                 { uz: 'Yangi salat', tg: 'Салати тару тоза', en: 'Fresh salad', zh: '鲜蔬沙拉', es: 'Ensalada fresca', fr: 'Salade fraîche', pt: 'Salada fresca' },
  'Лепёшка':                      { uz: 'Non', tg: 'Нон', en: 'Lepyoshka (flatbread)', zh: '馕', es: 'Pan plano (lepyoshka)', fr: 'Pain plat (lepiochka)', pt: 'Pão achatado (lepyoshka)' },
  'Чай с лимоном':                { uz: 'Limonli choy', tg: 'Чой бо лимӯ', en: 'Tea with lemon', zh: '柠檬茶', es: 'Té con limón', fr: 'Thé au citron', pt: 'Chá com limão' },
  'Кефир':                        { uz: 'Kefir', tg: 'Кефир', en: 'Kefir', zh: '开菲尔酸奶', es: 'Kéfir', fr: 'Kéfir', pt: 'Kefir' },
  'Дайао':                        { uz: 'Dayao', tg: 'Дайао', en: 'Dayao', zh: '大窑汽水', es: 'Dayao', fr: 'Dayao', pt: 'Dayao' },
  'Кола 0.33':                    { uz: 'Kola 0,33 l', tg: 'Кола 0,33 л', en: 'Cola 0.33 L', zh: '可乐 330毫升', es: 'Cola 0,33 l', fr: 'Cola 0,33 l', pt: 'Cola 0,33 l' },
  'Пепси':                        { uz: 'Pepsi', tg: 'Пепси', en: 'Pepsi', zh: '百事可乐', es: 'Pepsi', fr: 'Pepsi', pt: 'Pepsi' },
  'Фанта':                        { uz: 'Fanta', tg: 'Фанта', en: 'Fanta', zh: '芬达', es: 'Fanta', fr: 'Fanta', pt: 'Fanta' },
  'Спрайт':                       { uz: 'Sprite', tg: 'Спрайт', en: 'Sprite', zh: '雪碧', es: 'Sprite', fr: 'Sprite', pt: 'Sprite' },
  'Вода без газа':                { uz: 'Gazsiz suv', tg: 'Оби бегаз', en: 'Still water', zh: '纯净水', es: 'Agua sin gas', fr: 'Eau plate', pt: 'Água sem gás' },
  'Сок':                          { uz: 'Sharbat', tg: 'Шарбат', en: 'Juice', zh: '果汁', es: 'Zumo', fr: 'Jus', pt: 'Suco' },
  'Абрикосовый напиток':          { uz: 'Oʻrik ichimligi', tg: 'Нӯшокии зардолу', en: 'Apricot drink', zh: '杏子饮料', es: 'Bebida de albaricoque', fr: 'Boisson à l’abricot', pt: 'Bebida de damasco' },
  'Сок чёрной смородины':         { uz: 'Qora smorodina sharbati', tg: 'Шарбати қарағоти сиёҳ', en: 'Blackcurrant juice', zh: '黑加仑汁', es: 'Zumo de grosella negra', fr: 'Jus de cassis', pt: 'Suco de groselha-preta' },
  'Энергетик Горилла':            { uz: 'Gorilla energetik ichimligi', tg: 'Нӯшокии энергетикии Горилла', en: 'Gorilla energy drink', zh: 'Gorilla 大猩猩能量饮料', es: 'Bebida energética Gorilla', fr: 'Boisson énergisante Gorilla', pt: 'Energético Gorilla' },
  // Добавлены Рашидом в кассу, переводы 18.12.2026. ru — как показать по-русски, если в кассе опечатка.
  'Фатиршурбо':                   { uz: 'Fatirshoʻrva', tg: 'Фатиршӯрбо', en: 'Fatirshurbo (flatbread in broth)', zh: '法提尔汤泡饼', es: 'Fatirshurbo (pan en caldo)', fr: 'Fatirchourbo (galette dans un bouillon)', pt: 'Fatirshurbo (pão no caldo)' },
  'Котлет по Киевский':           { ru: 'Котлета по-киевски', uz: 'Kiyevcha kotlet', tg: 'Котлети киевӣ', en: 'Chicken Kiev', zh: '基辅鸡排', es: 'Pollo a la Kiev', fr: 'Poulet à la Kiev', pt: 'Frango à Kiev' },
  'Шашлык':                       { uz: 'Shashlik', tg: 'Шашлик', en: 'Shashlik (skewers)', zh: '烤肉串', es: 'Brochetas (shashlik)', fr: 'Brochettes (chachlik)', pt: 'Espetinhos (shashlik)' },
  'Горилла':                      { ru: 'Энергетик Горилла', uz: 'Gorilla energetik ichimligi', tg: 'Нӯшокии энергетикии Горилла', en: 'Gorilla energy drink', zh: 'Gorilla 大猩猩能量饮料', es: 'Bebida energética Gorilla', fr: 'Boisson énergisante Gorilla', pt: 'Energético Gorilla' },
  'Сок нфс':                      { ru: 'Сок NFC', uz: 'NFC sharbati', tg: 'Шарбати NFC', en: 'NFC juice (not from concentrate)', zh: 'NFC 非浓缩还原果汁', es: 'Zumo NFC', fr: 'Jus NFC', pt: 'Suco NFC' },
  'Сок добрый':                   { ru: 'Сок «Добрый»', uz: '«Dobriy» sharbati', tg: 'Шарбати «Добрый»', en: 'Dobry juice', zh: 'Dobry 果汁', es: 'Zumo Dobry', fr: 'Jus Dobry', pt: 'Suco Dobry' },
  'Другие напитки':               { uz: 'Boshqa ichimliklar', tg: 'Дигар нӯшокиҳо', en: 'Other drinks', zh: '其他饮品', es: 'Otras bebidas', fr: 'Autres boissons', pt: 'Outras bebidas' },
  'Сникерс':                      { uz: 'Snickers', tg: 'Сникерс', en: 'Snickers', zh: '士力架', es: 'Snickers', fr: 'Snickers', pt: 'Snickers' },
  'Махито':                       { uz: 'Moxito', tg: 'Мохито', en: 'Mojito', zh: '莫吉托', es: 'Mojito', fr: 'Mojito', pt: 'Mojito' },
  'Мохито':                       { uz: 'Moxito', tg: 'Мохито', en: 'Mojito', zh: '莫吉托', es: 'Mojito', fr: 'Mojito', pt: 'Mojito' }
};

/* 🔴 СОСТАВ БЛЮД. Пусто — Рашид ещё не давал данные.
 * Заполнять ТОЛЬКО с его слов. Формат:
 *
 *   'Плов': {
 *     ru: ['рис', 'баранина', 'морковь', 'лук', 'зира'],
 *     en: ['rice', 'lamb', 'carrot', 'onion', 'cumin'],
 *     zh: ['米饭', '羊肉', '胡萝卜', '洋葱', '孜然'],
 *     es: [...], fr: [...], pt: [...]
 *   },
 */
var COMP = {
  // Со слов Рашида 27-28.08.2026. «Специи» он расшифровал как соль,
  // чёрный перец и зира — это раскрыто во всех блюдах, где он написал «специи».
  'Плов': {
    ru: ['говядина', 'рис', 'морковь', 'лук', 'растительное масло', 'соль', 'перец чёрный', 'зира'],
    uz: ['mol goʻshti', 'guruch', 'sabzi', 'piyoz', 'oʻsimlik yogʻi', 'tuz', 'qora murch', 'zira'],
    tg: ['гӯшти гов', 'биринҷ', 'сабзӣ', 'пиёз', 'равғани растанӣ', 'намак', 'мурчи сиёҳ', 'зира'],
    en: ['beef', 'rice', 'carrot', 'onion', 'vegetable oil', 'salt', 'black pepper', 'cumin'],
    zh: ['牛肉', '大米', '胡萝卜', '洋葱', '植物油', '盐', '黑胡椒', '孜然'],
    es: ['ternera', 'arroz', 'zanahoria', 'cebolla', 'aceite vegetal', 'sal', 'pimienta negra', 'comino'],
    fr: ['bœuf', 'riz', 'carotte', 'oignon', 'huile végétale', 'sel', 'poivre noir', 'cumin'],
    pt: ['carne bovina', 'arroz', 'cenoura', 'cebola', 'óleo vegetal', 'sal', 'pimenta-do-reino', 'cominho']
  },
  'Свежий салат': {
    ru: ['помидор', 'огурец', 'лук', 'зелень'],
    uz: ['pomidor', 'bodring', 'piyoz', 'koʻkatlar'],
    tg: ['помидор', 'бодиринг', 'пиёз', 'кабудӣ'],
    en: ['tomato', 'cucumber', 'onion', 'fresh herbs'],
    zh: ['番茄', '黄瓜', '洋葱', '新鲜香草'],
    es: ['tomate', 'pepino', 'cebolla', 'hierbas frescas'],
    fr: ['tomate', 'concombre', 'oignon', 'herbes fraîches'],
    pt: ['tomate', 'pepino', 'cebola', 'ervas frescas']
  },
  'Оливье': {
    ru: ['куриное мясо', 'картофель', 'морковь', 'яйца куриные', 'зелёный горошек', 'солёный огурец', 'майонез'],
    uz: ['tovuq goʻshti', 'kartoshka', 'sabzi', 'tovuq tuxumi', 'koʻk noʻxat', 'tuzlangan bodring', 'mayonez'],
    tg: ['гӯшти мурғ', 'картошка', 'сабзӣ', 'тухми мурғ', 'нахӯди сабз', 'бодиринги шӯр', 'майонез'],
    en: ['chicken', 'potato', 'carrot', 'eggs', 'green peas', 'pickled cucumber', 'mayonnaise'],
    zh: ['鸡肉', '土豆', '胡萝卜', '鸡蛋', '青豌豆', '腌黄瓜', '蛋黄酱'],
    es: ['pollo', 'patata', 'zanahoria', 'huevo', 'guisantes', 'pepinillo', 'mayonesa'],
    fr: ['poulet', 'pomme de terre', 'carotte', 'œufs', 'petits pois', 'cornichon', 'mayonnaise'],
    pt: ['frango', 'batata', 'cenoura', 'ovos', 'ervilhas', 'pepino em conserva', 'maionese']
  },
  'Казан-кебаб': {
    ru: ['баранина', 'жареный картофель', 'растительное масло', 'соль', 'перец чёрный', 'зира'],
    uz: ['qoʻy goʻshti', 'qovurilgan kartoshka', 'oʻsimlik yogʻi', 'tuz', 'qora murch', 'zira'],
    tg: ['гӯшти гӯсфанд', 'картошкаи бирён', 'равғани растанӣ', 'намак', 'мурчи сиёҳ', 'зира'],
    en: ['lamb', 'fried potatoes', 'vegetable oil', 'salt', 'black pepper', 'cumin'],
    zh: ['羊肉', '炸土豆', '植物油', '盐', '黑胡椒', '孜然'],
    es: ['cordero', 'patatas fritas', 'aceite vegetal', 'sal', 'pimienta negra', 'comino'],
    fr: ['agneau', 'pommes de terre frites', 'huile végétale', 'sel', 'poivre noir', 'cumin'],
    pt: ['cordeiro', 'batatas fritas', 'óleo vegetal', 'sal', 'pimenta-do-reino', 'cominho']
  },
  'Шурпа': {
    ru: ['говядина', 'лук', 'морковь', 'картофель', 'помидор', 'болгарский перец', 'нут', 'соль', 'перец чёрный', 'зира'],
    uz: ['mol goʻshti', 'piyoz', 'sabzi', 'kartoshka', 'pomidor', 'bulgar qalampiri', 'noʻxat', 'tuz', 'qora murch', 'zira'],
    tg: ['гӯшти гов', 'пиёз', 'сабзӣ', 'картошка', 'помидор', 'қаламфури булғорӣ', 'нахӯд', 'намак', 'мурчи сиёҳ', 'зира'],
    en: ['beef', 'onion', 'carrot', 'potato', 'tomato', 'bell pepper', 'chickpeas', 'salt', 'black pepper', 'cumin'],
    zh: ['牛肉', '洋葱', '胡萝卜', '土豆', '番茄', '甜椒', '鹰嘴豆', '盐', '黑胡椒', '孜然'],
    es: ['ternera', 'cebolla', 'zanahoria', 'patata', 'tomate', 'pimiento', 'garbanzos', 'sal', 'pimienta negra', 'comino'],
    fr: ['bœuf', 'oignon', 'carotte', 'pomme de terre', 'tomate', 'poivron', 'pois chiches', 'sel', 'poivre noir', 'cumin'],
    pt: ['carne bovina', 'cebola', 'cenoura', 'batata', 'tomate', 'pimentão', 'grão-de-bico', 'sal', 'pimenta-do-reino', 'cominho']
  },
  'Мастава': {
    ru: ['говядина', 'растительное масло', 'лук', 'морковь', 'картофель', 'болгарский перец', 'рис', 'нут', 'соль', 'перец чёрный', 'зира'],
    uz: ['mol goʻshti', 'oʻsimlik yogʻi', 'piyoz', 'sabzi', 'kartoshka', 'bulgar qalampiri', 'guruch', 'noʻxat', 'tuz', 'qora murch', 'zira'],
    tg: ['гӯшти гов', 'равғани растанӣ', 'пиёз', 'сабзӣ', 'картошка', 'қаламфури булғорӣ', 'биринҷ', 'нахӯд', 'намак', 'мурчи сиёҳ', 'зира'],
    en: ['beef', 'vegetable oil', 'onion', 'carrot', 'potato', 'bell pepper', 'rice', 'chickpeas', 'salt', 'black pepper', 'cumin'],
    zh: ['牛肉', '植物油', '洋葱', '胡萝卜', '土豆', '甜椒', '大米', '鹰嘴豆', '盐', '黑胡椒', '孜然'],
    es: ['ternera', 'aceite vegetal', 'cebolla', 'zanahoria', 'patata', 'pimiento', 'arroz', 'garbanzos', 'sal', 'pimienta negra', 'comino'],
    fr: ['bœuf', 'huile végétale', 'oignon', 'carotte', 'pomme de terre', 'poivron', 'riz', 'pois chiches', 'sel', 'poivre noir', 'cumin'],
    pt: ['carne bovina', 'óleo vegetal', 'cebola', 'cenoura', 'batata', 'pimentão', 'arroz', 'grão-de-bico', 'sal', 'pimenta-do-reino', 'cominho']
  },
  'Чахохбили': {
    ru: ['курица', 'растительное масло', 'лук', 'томатная паста', 'помидоры', 'болгарский перец', 'базилик', 'соль', 'перец чёрный', 'зира'],
    uz: ['tovuq goʻshti', 'oʻsimlik yogʻi', 'piyoz', 'tomat pastasi', 'pomidor', 'bulgar qalampiri', 'rayhon', 'tuz', 'qora murch', 'zira'],
    tg: ['гӯшти мурғ', 'равғани растанӣ', 'пиёз', 'хамираи помидор', 'помидор', 'қаламфури булғорӣ', 'райҳон', 'намак', 'мурчи сиёҳ', 'зира'],
    en: ['chicken', 'vegetable oil', 'onion', 'tomato paste', 'tomatoes', 'bell pepper', 'basil', 'salt', 'black pepper', 'cumin'],
    zh: ['鸡肉', '植物油', '洋葱', '番茄膏', '番茄', '甜椒', '罗勒', '盐', '黑胡椒', '孜然'],
    es: ['pollo', 'aceite vegetal', 'cebolla', 'pasta de tomate', 'tomates', 'pimiento', 'albahaca', 'sal', 'pimienta negra', 'comino'],
    fr: ['poulet', 'huile végétale', 'oignon', 'concentré de tomate', 'tomates', 'poivron', 'basilic', 'sel', 'poivre noir', 'cumin'],
    pt: ['frango', 'óleo vegetal', 'cebola', 'extrato de tomate', 'tomates', 'pimentão', 'manjericão', 'sal', 'pimenta-do-reino', 'cominho']
  },
  'Чечевичный суп': {
    ru: ['чечевица', 'маргарин', 'лук', 'морковь', 'картофель', 'соль', 'перец чёрный', 'зира'],
    uz: ['yasmiq', 'margarin', 'piyoz', 'sabzi', 'kartoshka', 'tuz', 'qora murch', 'zira'],
    tg: ['наск', 'маргарин', 'пиёз', 'сабзӣ', 'картошка', 'намак', 'мурчи сиёҳ', 'зира'],
    en: ['lentils', 'margarine', 'onion', 'carrot', 'potato', 'salt', 'black pepper', 'cumin'],
    zh: ['小扁豆', '人造黄油', '洋葱', '胡萝卜', '土豆', '盐', '黑胡椒', '孜然'],
    es: ['lentejas', 'margarina', 'cebolla', 'zanahoria', 'patata', 'sal', 'pimienta negra', 'comino'],
    fr: ['lentilles', 'margarine', 'oignon', 'carotte', 'pomme de terre', 'sel', 'poivre noir', 'cumin'],
    pt: ['lentilhas', 'margarina', 'cebola', 'cenoura', 'batata', 'sal', 'pimenta-do-reino', 'cominho']
  },
  'Курутоб с мясом': {
    ru: ['айран', 'слоёное тесто', 'говядина', 'помидор', 'огурцы', 'зелень', 'соль'],
    uz: ['ayron', 'qatlamali xamir', 'mol goʻshti', 'pomidor', 'bodring', 'koʻkatlar', 'tuz'],
    tg: ['айрон', 'хамири қабат-қабат', 'гӯшти гов', 'помидор', 'бодиринг', 'кабудӣ', 'намак'],
    en: ['ayran (fermented milk)', 'puff pastry', 'beef', 'tomato', 'cucumber', 'fresh herbs', 'salt'],
    zh: ['艾兰酸奶', '千层饼', '牛肉', '番茄', '黄瓜', '新鲜香草', '盐'],
    es: ['ayrán (leche fermentada)', 'hojaldre', 'ternera', 'tomate', 'pepino', 'hierbas frescas', 'sal'],
    fr: ['ayran (lait fermenté)', 'pâte feuilletée', 'bœuf', 'tomate', 'concombre', 'herbes fraîches', 'sel'],
    pt: ['ayran (leite fermentado)', 'massa folhada', 'carne bovina', 'tomate', 'pepino', 'ervas frescas', 'sal']
  },
  'Курутоб': {
    ru: ['айран', 'слоёное тесто', 'помидор', 'огурцы', 'зелень', 'соль'],
    uz: ['ayron', 'qatlamali xamir', 'pomidor', 'bodring', 'koʻkatlar', 'tuz'],
    tg: ['айрон', 'хамири қабат-қабат', 'помидор', 'бодиринг', 'кабудӣ', 'намак'],
    en: ['ayran (fermented milk)', 'puff pastry', 'tomato', 'cucumber', 'fresh herbs', 'salt'],
    zh: ['艾兰酸奶', '千层饼', '番茄', '黄瓜', '新鲜香草', '盐'],
    es: ['ayrán (leche fermentada)', 'hojaldre', 'tomate', 'pepino', 'hierbas frescas', 'sal'],
    fr: ['ayran (lait fermenté)', 'pâte feuilletée', 'tomate', 'concombre', 'herbes fraîches', 'sel'],
    pt: ['ayran (leite fermentado)', 'massa folhada', 'tomate', 'pepino', 'ervas frescas', 'sal']
  },
  'Котлета с жареным картофелем': {
    ru: ['курица', 'сливочное масло', 'жареный картофель', 'соус', 'соль', 'перец чёрный', 'зира'],
    uz: ['tovuq goʻshti', 'sariyogʻ', 'qovurilgan kartoshka', 'sous', 'tuz', 'qora murch', 'zira'],
    tg: ['гӯшти мурғ', 'равғани маска', 'картошкаи бирён', 'соус', 'намак', 'мурчи сиёҳ', 'зира'],
    en: ['chicken', 'butter', 'fried potatoes', 'sauce', 'salt', 'black pepper', 'cumin'],
    zh: ['鸡肉', '黄油', '炸土豆', '酱汁', '盐', '黑胡椒', '孜然'],
    es: ['pollo', 'mantequilla', 'patatas fritas', 'salsa', 'sal', 'pimienta negra', 'comino'],
    fr: ['poulet', 'beurre', 'pommes de terre frites', 'sauce', 'sel', 'poivre noir', 'cumin'],
    pt: ['frango', 'manteiga', 'batatas fritas', 'molho', 'sal', 'pimenta-do-reino', 'cominho']
  },
  'Лепёшка': {
    ru: ['мука', 'вода', 'соль'],
    uz: ['bugʻdoy uni', 'suv', 'tuz'],
    tg: ['орди гандум', 'об', 'намак'],
    en: ['wheat flour', 'water', 'salt'],
    zh: ['小麦面粉', '水', '盐'],
    es: ['harina de trigo', 'agua', 'sal'],
    fr: ['farine de blé', 'eau', 'sel'],
    pt: ['farinha de trigo', 'água', 'sal']
  }
};
