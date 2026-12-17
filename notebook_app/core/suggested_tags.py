"""Curated catalog of 200 common note tags in all 10 supported languages."""

from __future__ import annotations

import random
from typing import Iterable

from notebook_app.core.i18n import SUPPORTED_LANGS

COMMON_TAGS_COUNT = 200
DEFAULT_SUGGESTION_BATCH_SIZE = 10

COMMON_TAGS: dict[str, tuple[str, ...]] = {
    "ar": (
        # 1-20: General, Priority & Workflow
        "عمل", "شخصي", "مهم", "عاجل", "فكرة", "مهام", "منجز", "قيد التنفيذ", "تذكير", "متابعة",
        "أولوية", "مسودة", "مراجعة", "أرشيف", "مفضلة", "هدف", "خطة", "قائمة تحقق", "ملخص", "سريع",
        # 21-40: Time, Schedule & Events
        "اليوم", "غدًا", "أسبوعي", "شهري", "سنوي", "يومي", "عطلة نهاية الأسبوع", "عطلة", "موعد نهائي", "موعد",
        "اجتماع", "حدث", "عيد ميلاد", "ذكرى", "جدول", "تقويم", "موسم", "روتين", "محطة مهمة", "سجل",
        # 41-60: Home, Family & Everyday Life
        "منزل", "عائلة", "أطفال", "والدان", "أصدقاء", "تسوق", "بقالة", "مطبخ", "وصفة", "وجبة",
        "تنظيف", "صيانة", "إصلاح", "أثاث", "ديكور", "حديقة", "حيوانات أليفة", "هدية", "ملابس", "انتقال",
        # 61-80: Finance & Business
        "مالية", "ميزانية", "مصروف", "دخل", "فاتورة", "إيصال", "فواتير", "راتب", "ادخار", "استثمار",
        "بنك", "ضرائب", "تأمين", "إيجار", "عقد", "عميل", "مشروع", "أعمال", "تسويق", "مبيعات",
        # 81-100: Products, Prices & Decisions
        "منتج", "سعر", "خصم", "مقارنة", "ضمان", "طلبية", "توصيل", "مورد", "مخزون", "جودة",
        "ملاحظات", "قرار", "تفاوض", "عرض سعر", "تقرير", "عرض تقديمي", "فريق", "مسار مهني", "عمل حر", "شركة ناشئة",
        # 101-120: Study, Reading & Knowledge
        "دراسة", "كتاب", "قراءة", "بحث", "مرجع", "اقتباس", "مقال", "دورة", "محاضرة", "امتحان",
        "جامعة", "مدرسة", "مكتبة", "لغة", "مفردات", "كتابة", "علوم", "رياضيات", "فيزياء", "فلسفة",
        # 121-140: Technology, Coding & Web
        "تقنية", "برمجيات", "تطبيق", "موقع إلكتروني", "رابط", "برمجة", "قاعدة بيانات", "خادم", "شبكة", "أمن",
        "نسخ احتياطي", "عتاد", "هاتف", "حاسوب", "تصميم", "أداة", "شرح", "حل مشكلات", "ذكاء اصطناعي", "سحابة",
        # 141-160: Health, Fitness & Wellbeing
        "صحة", "طبي", "طبيب", "دواء", "صيدلية", "لياقة", "تمرين", "رياضة", "تغذية", "حمية",
        "نوم", "عادة", "تأمل", "أسنان", "عيادة", "عافية", "جري", "مشي", "ترطيب", "فحص طبي",
        # 161-180: Travel, Places, Culture & Media
        "سفر", "رحلة", "فندق", "طيران", "جواز سفر", "خريطة", "موقع", "عنوان", "جهة اتصال", "مطعم",
        "مقهى", "فيلم", "موسيقى", "بودكاست", "تصوير", "فن", "هواية", "طبيعة", "تخييم", "سيارة",
        # 181-200: Agriculture, Environment, Energy, Engineering & Legal
        "زراعة", "نبات", "تربة", "ري", "تسميد", "مكافحة آفات", "حصاد", "طقس", "مياه", "كهرباء",
        "طاقة", "وقود", "عداد", "هندسة", "بناء", "قياس", "تجربة", "مختبر", "سلامة", "قانوني",
    ),
    "en": (
        # 1-20: General, Priority & Workflow
        "work", "personal", "important", "urgent", "idea", "todo", "done", "in progress", "reminder", "follow-up",
        "priority", "draft", "review", "archive", "favorite", "goal", "plan", "checklist", "summary", "quick",
        # 21-40: Time, Schedule & Events
        "today", "tomorrow", "weekly", "monthly", "yearly", "daily", "weekend", "holiday", "deadline", "appointment",
        "meeting", "event", "birthday", "anniversary", "schedule", "calendar", "season", "routine", "milestone", "history",
        # 41-60: Home, Family & Everyday Life
        "home", "family", "kids", "parents", "friends", "shopping", "groceries", "kitchen", "recipe", "meal",
        "cleaning", "maintenance", "repair", "furniture", "decor", "garden", "pets", "gift", "clothing", "moving",
        # 61-80: Finance & Business
        "finance", "budget", "expense", "income", "invoice", "receipt", "bills", "salary", "savings", "investment",
        "bank", "tax", "insurance", "rent", "contract", "client", "project", "business", "marketing", "sales",
        # 81-100: Products, Prices & Decisions
        "product", "price", "discount", "comparison", "warranty", "order", "delivery", "supplier", "inventory", "quality",
        "feedback", "decision", "negotiation", "proposal", "report", "presentation", "team", "career", "freelance", "startup",
        # 101-120: Study, Reading & Knowledge
        "study", "book", "reading", "research", "reference", "quote", "article", "course", "lecture", "exam",
        "university", "school", "library", "language", "vocabulary", "writing", "science", "math", "physics", "philosophy",
        # 121-140: Technology, Coding & Web
        "tech", "software", "app", "website", "bookmark", "coding", "database", "server", "network", "security",
        "backup", "hardware", "phone", "computer", "design", "tool", "tutorial", "troubleshooting", "ai", "cloud",
        # 141-160: Health, Fitness & Wellbeing
        "health", "medical", "doctor", "medicine", "pharmacy", "fitness", "workout", "sport", "nutrition", "diet",
        "sleep", "habit", "mindfulness", "dental", "clinic", "wellness", "running", "walking", "hydration", "checkup",
        # 161-180: Travel, Places, Culture & Media
        "travel", "trip", "hotel", "flight", "passport", "map", "location", "address", "contact", "restaurant",
        "cafe", "movie", "music", "podcast", "photography", "art", "hobby", "nature", "camping", "car",
        # 181-200: Agriculture, Environment, Energy, Engineering & Legal
        "agriculture", "plant", "soil", "irrigation", "fertilizer", "pest control", "harvest", "weather", "water", "electricity",
        "energy", "fuel", "meter", "engineering", "construction", "measurement", "experiment", "lab", "safety", "legal",
    ),
    "fr": (
        # 1-20: General, Priority & Workflow
        "travail", "personnel", "important", "urgent", "idée", "à faire", "terminé", "en cours", "rappel", "suivi",
        "priorité", "brouillon", "révision", "archive", "favori", "objectif", "plan", "liste", "résumé", "rapide",
        # 21-40: Time, Schedule & Events
        "aujourd'hui", "demain", "hebdomadaire", "mensuel", "annuel", "quotidien", "week-end", "vacances", "échéance", "rendez-vous",
        "réunion", "événement", "anniversaire", "commémoration", "emploi du temps", "calendrier", "saison", "routine", "jalon", "historique",
        # 41-60: Home, Family & Everyday Life
        "maison", "famille", "enfants", "parents", "amis", "achats", "courses", "cuisine", "recette", "repas",
        "ménage", "entretien", "réparation", "mobilier", "décoration", "jardin", "animaux", "cadeau", "vêtements", "déménagement",
        # 61-80: Finance & Business
        "finances", "budget", "dépense", "revenu", "facture", "reçu", "factures", "salaire", "épargne", "investissement",
        "banque", "impôts", "assurance", "loyer", "contrat", "client", "projet", "affaires", "marketing", "ventes",
        # 81-100: Products, Prices & Decisions
        "produit", "prix", "réduction", "comparaison", "garantie", "commande", "livraison", "fournisseur", "inventaire", "qualité",
        "retour", "décision", "négociation", "proposition", "rapport", "présentation", "équipe", "carrière", "indépendant", "startup",
        # 101-120: Study, Reading & Knowledge
        "étude", "livre", "lecture", "recherche", "référence", "citation", "article", "cours", "conférence", "examen",
        "université", "école", "bibliothèque", "langue", "vocabulaire", "écriture", "science", "maths", "physique", "philosophie",
        # 121-140: Technology, Coding & Web
        "technologie", "logiciel", "application", "site web", "lien", "programmation", "base de données", "serveur", "réseau", "sécurité",
        "sauvegarde", "matériel", "téléphone", "ordinateur", "design", "outil", "tutoriel", "dépannage", "IA", "cloud",
        # 141-160: Health, Fitness & Wellbeing
        "santé", "médical", "médecin", "médicament", "pharmacie", "forme", "entraînement", "sport", "nutrition", "régime",
        "sommeil", "habitude", "méditation", "dentaire", "clinique", "bien-être", "course à pied", "marche", "hydratation", "bilan",
        # 161-180: Travel, Places, Culture & Media
        "voyage", "excursion", "hôtel", "vol", "passeport", "carte", "lieu", "adresse", "contact", "restaurant",
        "café", "film", "musique", "podcast", "photographie", "art", "loisir", "nature", "camping", "voiture",
        # 181-200: Agriculture, Environment, Energy, Engineering & Legal
        "agriculture", "plante", "sol", "irrigation", "engrais", "phytosanitaire", "récolte", "météo", "eau", "électricité",
        "énergie", "carburant", "compteur", "ingénierie", "construction", "mesure", "expérience", "laboratoire", "prévention", "juridique",
    ),
    "es": (
        # 1-20: General, Priority & Workflow
        "trabajo", "personal", "importante", "urgente", "idea", "pendiente", "completado", "en curso", "recordatorio", "seguimiento",
        "prioridad", "borrador", "revisión", "archivo", "favorito", "objetivo", "plan", "lista", "resumen", "rápido",
        # 21-40: Time, Schedule & Events
        "hoy", "mañana", "semanal", "mensual", "anual", "diario", "fin de semana", "vacaciones", "fecha límite", "cita",
        "reunión", "evento", "cumpleaños", "aniversario", "horario", "calendario", "temporada", "rutina", "hito", "historial",
        # 41-60: Home, Family & Everyday Life
        "hogar", "familia", "niños", "padres", "amigos", "compras", "supermercado", "cocina", "receta", "comida",
        "limpieza", "mantenimiento", "reparación", "muebles", "decoración", "jardín", "mascotas", "regalo", "ropa", "mudanza",
        # 61-80: Finance & Business
        "finanzas", "presupuesto", "gasto", "ingreso", "factura", "recibo", "cuentas", "salario", "ahorro", "inversión",
        "banco", "impuestos", "seguro", "alquiler", "contrato", "cliente", "proyecto", "negocio", "marketing", "ventas",
        # 81-100: Products, Prices & Decisions
        "producto", "precio", "descuento", "comparación", "garantía", "pedido", "entrega", "proveedor", "inventario", "calidad",
        "comentarios", "decisión", "negociación", "propuesta", "informe", "presentación", "equipo", "carrera", "freelance", "startup",
        # 101-120: Study, Reading & Knowledge
        "estudio", "libro", "lectura", "investigación", "referencia", "cita textual", "artículo", "curso", "clase", "examen",
        "universidad", "escuela", "biblioteca", "idioma", "vocabulario", "escritura", "ciencia", "matemáticas", "física", "filosofía",
        # 121-140: Technology, Coding & Web
        "tecnología", "software", "aplicación", "sitio web", "enlace", "programación", "base de datos", "servidor", "red", "seguridad",
        "respaldo", "hardware", "teléfono", "computadora", "diseño", "herramienta", "tutorial", "solución", "IA", "nube",
        # 141-160: Health, Fitness & Wellbeing
        "salud", "médico", "doctor", "medicina", "farmacia", "fitness", "entrenamiento", "deporte", "nutrición", "dieta",
        "sueño", "hábito", "meditación", "dental", "clínica", "bienestar", "correr", "caminata", "hidratación", "chequeo",
        # 161-180: Travel, Places, Culture & Media
        "viaje", "excursión", "hotel", "vuelo", "pasaporte", "mapa", "ubicación", "dirección", "contacto", "restaurante",
        "cafetería", "película", "música", "pódcast", "fotografía", "arte", "pasatiempo", "naturaleza", "campamento", "coche",
        # 181-200: Agriculture, Environment, Energy, Engineering & Legal
        "agricultura", "planta", "suelo", "riego", "fertilizante", "plagas", "cosecha", "clima", "agua", "electricidad",
        "energía", "combustible", "medidor", "ingeniería", "construcción", "medición", "experimento", "laboratorio", "prevención", "legal",
    ),
    "de": (
        # 1-20: General, Priority & Workflow
        "Arbeit", "Persönlich", "Wichtig", "Dringend", "Idee", "Aufgaben", "Erledigt", "In Arbeit", "Erinnerung", "Nachverfolgung",
        "Priorität", "Entwurf", "Überprüfung", "Archiv", "Favorit", "Ziel", "Plan", "Checkliste", "Zusammenfassung", "Schnell",
        # 21-40: Time, Schedule & Events
        "Heute", "Morgen", "Wöchentlich", "Monatlich", "Jährlich", "Täglich", "Wochenende", "Urlaub", "Frist", "Termin",
        "Besprechung", "Ereignis", "Geburtstag", "Jahrestag", "Zeitplan", "Kalender", "Saison", "Routine", "Meilenstein", "Verlauf",
        # 41-60: Home, Family & Everyday Life
        "Zuhause", "Familie", "Kinder", "Eltern", "Freunde", "Einkauf", "Lebensmittel", "Küche", "Rezept", "Mahlzeit",
        "Reinigung", "Wartung", "Reparatur", "Möbel", "Dekoration", "Garten", "Haustiere", "Geschenk", "Kleidung", "Umzug",
        # 61-80: Finance & Business
        "Finanzen", "Budget", "Ausgabe", "Einkommen", "Rechnung", "Quittung", "Rechnungen", "Gehalt", "Ersparnisse", "Investition",
        "Bank", "Steuern", "Versicherung", "Miete", "Vertrag", "Kunde", "Projekt", "Geschäft", "Marketing", "Verkauf",
        # 81-100: Products, Prices & Decisions
        "Produkt", "Preis", "Rabatt", "Vergleich", "Garantie", "Bestellung", "Lieferung", "Lieferant", "Bestand", "Qualität",
        "Feedback", "Entscheidung", "Verhandlung", "Angebot", "Bericht", "Präsentation", "Team", "Karriere", "Freiberuf", "Startup",
        # 101-120: Study, Reading & Knowledge
        "Studium", "Buch", "Lesen", "Forschung", "Quelle", "Zitat", "Artikel", "Kurs", "Vorlesung", "Prüfung",
        "Universität", "Schule", "Bibliothek", "Sprache", "Wortschatz", "Schreiben", "Wissenschaft", "Mathematik", "Physik", "Philosophie",
        # 121-140: Technology, Coding & Web
        "Technik", "Software", "App", "Webseite", "Link", "Programmierung", "Datenbank", "Server", "Netzwerk", "Sicherheit",
        "Sicherung", "Hardware", "Telefon", "Computer", "Design", "Werkzeug", "Anleitung", "Fehlerbehebung", "KI", "Cloud",
        # 141-160: Health, Fitness & Wellbeing
        "Gesundheit", "Medizin", "Arzt", "Medikament", "Apotheke", "Fitness", "Training", "Sport", "Ernährung", "Diät",
        "Schlaf", "Gewohnheit", "Achtsamkeit", "Zahnarzt", "Klinik", "Wohlbefinden", "Laufen", "Spaziergang", "Hydration", "Vorsorge",
        # 161-180: Travel, Places, Culture & Media
        "Reise", "Ausflug", "Hotel", "Flug", "Reisepass", "Karte", "Ort", "Adresse", "Kontakt", "Restaurant",
        "Café", "Film", "Musik", "Podcast", "Fotografie", "Kunst", "Hobby", "Natur", "Camping", "Auto",
        # 181-200: Agriculture, Environment, Energy, Engineering & Legal
        "Landwirtschaft", "Pflanze", "Boden", "Bewässerung", "Dünger", "Pflanzenschutz", "Ernte", "Wetter", "Wasser", "Strom",
        "Energie", "Kraftstoff", "Zähler", "Ingenieurwesen", "Bauwesen", "Messung", "Experiment", "Labor", "Arbeitsschutz", "Recht",
    ),
    "it": (
        # 1-20: General, Priority & Workflow
        "lavoro", "personale", "importante", "urgente", "idea", "da fare", "completato", "in corso", "promemoria", "seguito",
        "priorità", "bozza", "revisione", "archivio", "preferito", "obiettivo", "piano", "lista", "riepilogo", "rapido",
        # 21-40: Time, Schedule & Events
        "oggi", "domani", "settimanale", "mensile", "annuale", "giornaliero", "fine settimana", "vacanza", "scadenza", "appuntamento",
        "riunione", "evento", "compleanno", "anniversario", "programma", "calendario", "stagione", "routine", "traguardo", "cronologia",
        # 41-60: Home, Family & Everyday Life
        "casa", "famiglia", "bambini", "genitori", "amici", "acquisti", "alimentari", "cucina", "ricetta", "pasto",
        "pulizia", "manutenzione", "riparazione", "mobili", "arredamento", "giardino", "animali", "regalo", "abbigliamento", "trasloco",
        # 61-80: Finance & Business
        "finanza", "bilancio", "spese", "reddito", "fattura", "ricevuta", "bollette", "stipendio", "risparmio", "investimento",
        "banca", "tasse", "assicurazione", "affitto", "contratto", "cliente", "progetto", "affari", "marketing", "vendite",
        # 81-100: Products, Prices & Decisions
        "prodotto", "prezzo", "sconto", "confronto", "garanzia", "ordine", "consegna", "fornitore", "inventario", "qualità",
        "riscontro", "decisione", "trattativa", "proposta", "rapporto", "presentazione", "squadra", "carriera", "freelance", "startup",
        # 101-120: Study, Reading & Knowledge
        "studio", "libro", "lettura", "ricerca", "riferimento", "citazione", "articolo", "corso", "lezione", "esame",
        "università", "scuola", "biblioteca", "lingua", "vocabolario", "scrittura", "scienza", "matematica", "fisica", "filosofia",
        # 121-140: Technology, Coding & Web
        "tecnologia", "software", "app", "sito web", "collegamento", "programmazione", "database", "server", "rete", "sicurezza",
        "backup", "hardware", "telefono", "computer", "design", "strumento", "guida", "risoluzione", "IA", "cloud",
        # 141-160: Health, Fitness & Wellbeing
        "salute", "medico", "dottore", "farmaco", "farmacia", "fitness", "allenamento", "sport", "nutrizione", "dieta",
        "sonno", "abitudine", "meditazione", "dentista", "clinica", "benessere", "corsa", "camminata", "idratazione", "controllo",
        # 161-180: Travel, Places, Culture & Media
        "viaggio", "gita", "hotel", "volo", "passaporto", "mappa", "luogo", "indirizzo", "contatto", "ristorante",
        "caffetteria", "film", "musica", "podcast", "fotografia", "arte", "hobby", "natura", "campeggio", "auto",
        # 181-200: Agriculture, Environment, Energy, Engineering & Legal
        "agricoltura", "pianta", "suolo", "irrigazione", "fertilizzante", "antiparassitari", "raccolto", "meteo", "acqua", "elettricità",
        "energia", "carburante", "contatore", "ingegneria", "edilizia", "misurazione", "esperimento", "laboratorio", "prevenzione", "legale",
    ),
    "zh": (
        # 1-20: General, Priority & Workflow
        "工作", "个人", "重要", "紧急", "想法", "待办", "已完成", "进行中", "提醒", "跟进",
        "优先级", "草稿", "复盘", "归档", "收藏", "目标", "计划", "清单", "总结", "快捷",
        # 21-40: Time, Schedule & Events
        "今天", "明天", "每周", "每月", "每年", "每日", "周末", "假期", "截止日期", "日程",
        "会议", "活动", "生日", "纪念日", "时间表", "日历", "季节", "日常", "里程碑", "记录",
        # 41-60: Home, Family & Everyday Life
        "家庭", "家人", "孩子", "父母", "朋友", "购物", "买菜", "厨房", "食谱", "餐饮",
        "清洁", "维护", "维修", "家具", "装修", "花园", "宠物", "礼物", "服装", "搬家",
        # 61-80: Finance & Business
        "财务", "预算", "支出", "收入", "发票", "收据", "账单", "工资", "储蓄", "投资",
        "银行", "税务", "保险", "房租", "合同", "客户", "项目", "商业", "营销", "销售",
        # 81-100: Products, Prices & Decisions
        "产品", "价格", "折扣", "对比", "质保", "订单", "配送", "供应商", "库存", "质量",
        "反馈", "决策", "谈判", "报价", "报告", "演示", "团队", "职业", "自由职业", "创业",
        # 101-120: Study, Reading & Knowledge
        "学习", "书籍", "阅读", "研究", "参考", "引用", "文章", "课程", "讲座", "考试",
        "大学", "学校", "图书馆", "语言", "词汇", "写作", "科学", "数学", "物理", "哲学",
        # 121-140: Technology, Coding & Web
        "科技", "软件", "应用", "网站", "链接", "编程", "数据库", "服务器", "网络", "安全",
        "备份", "硬件", "手机", "电脑", "设计", "工具", "教程", "排错", "人工智能", "云计算",
        # 141-160: Health, Fitness & Wellbeing
        "健康", "医疗", "医生", "药品", "药房", "健身", "锻炼", "运动", "营养", "饮食",
        "睡眠", "习惯", "冥想", "牙科", "诊所", "养生", "跑步", "步行", "补水", "体检",
        # 161-180: Travel, Places, Culture & Media
        "旅行", "出行", "酒店", "航班", "护照", "地图", "位置", "地址", "联系人", "餐厅",
        "咖啡馆", "电影", "音乐", "播客", "摄影", "艺术", "爱好", "自然", "露营", "汽车",
        # 181-200: Agriculture, Environment, Energy, Engineering & Legal
        "农业", "植物", "土壤", "灌溉", "肥料", "病虫害", "收获", "天气", "水资源", "电力",
        "能源", "燃料", "仪表", "工程", "建筑", "测量", "实验", "实验室", "安全防护", "法律",
    ),
    "ja": (
        # 1-20: General, Priority & Workflow
        "仕事", "個人", "重要", "緊急", "アイデア", "タスク", "完了", "進行中", "リマインダー", "フォロー",
        "優先", "下書き", "確認", "アーカイブ", "お気に入り", "目標", "計画", "チェックリスト", "要約", "クイック",
        # 21-40: Time, Schedule & Events
        "今日", "明日", "毎週", "毎月", "毎年", "毎日", "週末", "休暇", "締切", "予定",
        "会議", "イベント", "誕生日", "記念日", "スケジュール", "カレンダー", "季節", "習慣", "節目", "履歴",
        # 41-60: Home, Family & Everyday Life
        "自宅", "家族", "子ども", "両親", "友人", "買い物", "食材", "キッチン", "レシピ", "食事",
        "掃除", "点検", "修理", "家具", "インテリア", "庭", "ペット", "ギフト", "衣類", "引越し",
        # 61-80: Finance & Business
        "家計", "予算", "支出", "収入", "請求書", "領収書", "光熱費", "給与", "貯金", "投資",
        "銀行", "税金", "保険", "家賃", "契約", "顧客", "プロジェクト", "ビジネス", "広報", "営業",
        # 81-100: Products, Prices & Decisions
        "製品", "価格", "割引", "比較", "保証", "注文", "配送", "仕入先", "在庫", "品質",
        "意見", "決定", "交渉", "見積", "報告", "発表", "チーム", "キャリア", "独立", "起業",
        # 101-120: Study, Reading & Knowledge
        "勉強", "本", "読書", "調査", "参考", "引用", "記事", "講座", "講義", "試験",
        "大学", "学校", "図書館", "語学", "語彙", "執筆", "科学", "数学", "物理", "哲学",
        # 121-140: Technology, Coding & Web
        "技術", "ソフト", "アプリ", "サイト", "リンク", "開発", "DB", "サーバー", "通信", "セキュリティ",
        "バックアップ", "機器", "スマホ", "PC", "デザイン", "ツール", "手順", "解決", "AI", "クラウド",
        # 141-160: Health, Fitness & Wellbeing
        "健康", "医療", "医師", "薬", "薬局", "運動", "筋トレ", "スポーツ", "栄養", "ダイエット",
        "睡眠", "日課", "瞑想", "歯科", "医院", "体調", "ランニング", "散歩", "水分", "検診",
        # 161-180: Travel, Places, Culture & Media
        "旅行", "出張", "ホテル", "航空", "パスポート", "地図", "場所", "住所", "連絡先", "飲食店",
        "カフェ", "映画", "音楽", "ラジオ", "写真", "美術", "趣味", "自然", "キャンプ", "車",
        # 181-200: Agriculture, Environment, Energy, Engineering & Legal
        "農業", "植物", "土壌", "灌漑", "肥料", "防除", "収穫", "天気", "水", "電気",
        "エネルギー", "燃料", "メーター", "工学", "建設", "計測", "実験", "研究室", "安全", "法律",
    ),
    "ru": (
        # 1-20: General, Priority & Workflow
        "работа", "личное", "важно", "срочно", "идея", "задачи", "готово", "в процессе", "напоминание", "контроль",
        "приоритет", "черновик", "проверка", "архив", "избранное", "цель", "план", "чек-лист", "итог", "быстро",
        # 21-40: Time, Schedule & Events
        "сегодня", "завтра", "еженедельно", "ежемесячно", "ежегодно", "ежедневно", "выходные", "отпуск", "срок", "встреча",
        "совещание", "событие", "день рождения", "годовщина", "график", "календарь", "сезон", "рутина", "этап", "журнал",
        # 41-60: Home, Family & Everyday Life
        "дом", "семья", "дети", "родители", "друзья", "покупки", "продукты", "кухня", "рецепт", "еда",
        "уборка", "обслуживание", "ремонт", "мебель", "интерьер", "сад", "питомцы", "подарок", "одежда", "переезд",
        # 61-80: Finance & Business
        "финансы", "бюджет", "расходы", "доходы", "счёт", "чек", "оплата", "зарплата", "сбережения", "инвестиции",
        "банк", "налоги", "страховка", "аренда", "договор", "клиент", "проект", "бизнес", "маркетинг", "продажи",
        # 81-100: Products, Prices & Decisions
        "товар", "цена", "скидка", "сравнение", "гарантия", "заказ", "доставка", "поставщик", "склад", "качество",
        "отзыв", "решение", "переговоры", "предложение", "отчёт", "презентация", "команда", "карьера", "фриланс", "стартап",
        # 101-120: Study, Reading & Knowledge
        "учёба", "книга", "чтение", "исследование", "источник", "цитата", "статья", "курс", "лекция", "экзамен",
        "университет", "школа", "библиотека", "язык", "словарь", "текст", "наука", "математика", "физика", "философия",
        # 121-140: Technology, Coding & Web
        "технологии", "программы", "приложение", "сайт", "ссылка", "код", "база данных", "сервер", "сеть", "защита",
        "бэкап", "техника", "телефон", "компьютер", "дизайн", "инструмент", "инструкция", "отладка", "ИИ", "облако",
        # 141-160: Health, Fitness & Wellbeing
        "здоровье", "медицина", "врач", "лекарство", "аптека", "фитнес", "тренировка", "спорт", "питание", "диета",
        "сон", "привычка", "медитация", "стоматолог", "клиника", "самочувствие", "бег", "прогулка", "гидратация", "осмотр",
        # 161-180: Travel, Places, Culture & Media
        "путешествие", "поездка", "отель", "перелёт", "паспорт", "карта", "место", "адрес", "контакт", "ресторан",
        "кафе", "фильм", "музыка", "подкаст", "фото", "искусство", "хобби", "природа", "кемпинг", "авто",
        # 181-200: Agriculture, Environment, Energy, Engineering & Legal
        "сельхоз", "растение", "почва", "полив", "удобрение", "вредители", "урожай", "погода", "вода", "электричество",
        "энергия", "топливо", "счётчик", "инженерия", "стройка", "измерение", "опыт", "лаборатория", "безопасность", "право",
    ),
    "tr": (
        # 1-20: General, Priority & Workflow
        "iş", "kişisel", "önemli", "acil", "fikir", "yapılacak", "tamamlandı", "devam eden", "hatırlatma", "takip",
        "öncelik", "taslak", "inceleme", "arşiv", "favori", "hedef", "plan", "kontrol listesi", "özet", "hızlı",
        # 21-40: Time, Schedule & Events
        "bugün", "yarın", "haftalık", "aylık", "yıllık", "günlük", "hafta sonu", "tatil", "son tarih", "randevu",
        "toplantı", "etkinlik", "doğum günü", "yıl dönümü", "program", "takvim", "mevsim", "rutin", "dönüm noktası", "kayıt",
        # 41-60: Home, Family & Everyday Life
        "ev", "aile", "çocuklar", "ebeveyn", "arkadaşlar", "alışveriş", "market", "mutfak", "tarif", "yemek",
        "temizlik", "bakım", "tamir", "mobilya", "dekorasyon", "bahçe", "evcil hayvan", "hediye", "giyim", "taşınma",
        # 61-80: Finance & Business
        "finans", "bütçe", "gider", "gelir", "fatura", "fiş", "faturalar", "maaş", "birikim", "yatırım",
        "banka", "vergi", "sigorta", "kira", "sözleşme", "müşteri", "proje", "ticaret", "pazarlama", "satış",
        # 81-100: Products, Prices & Decisions
        "ürün", "fiyat", "indirim", "karşılaştırma", "garanti", "sipariş", "teslimat", "tedarikçi", "stok", "kalite",
        "geri bildirim", "karar", "pazarlık", "teklif", "rapor", "sunum", "ekip", "kariyer", "serbest", "girişim",
        # 101-120: Study, Reading & Knowledge
        "ders", "kitap", "okuma", "araştırma", "kaynak", "alıntı", "makale", "kurs", "seminer", "sınav",
        "üniversite", "okul", "kütüphane", "dil", "kelime", "yazı", "bilim", "matematik", "fizik", "felsefe",
        # 121-140: Technology, Coding & Web
        "teknoloji", "yazılım", "uygulama", "web sitesi", "bağlantı", "kodlama", "veritabanı", "sunucu", "ağ", "güvenlik",
        "yedekleme", "donanım", "telefon", "bilgisayar", "tasarım", "araç", "rehber", "çözüm", "yapay zeka", "bulut",
        # 141-160: Health, Fitness & Wellbeing
        "sağlık", "tıbbi", "doktor", "ilaç", "eczane", "fitness", "egzersiz", "spor", "beslenme", "diyet",
        "uyku", "alışkanlık", "meditasyon", "dişçi", "klinik", "iyilik", "koşu", "yürüyüş", "sıvı", "muayene",
        # 161-180: Travel, Places, Culture & Media
        "seyahat", "gezi", "otel", "uçuş", "pasaport", "harita", "konum", "adres", "kişi", "restoran",
        "kafe", "film", "müzik", "podcast", "fotoğraf", "sanat", "hobi", "doğa", "kamp", "araba",
        # 181-200: Agriculture, Environment, Energy, Engineering & Legal
        "tarım", "bitki", "toprak", "sulama", "gübre", "zararlılar", "hasat", "hava durumu", "su", "elektrik",
        "enerji", "yakıt", "sayaç", "mühendislik", "inşaat", "ölçüm", "deney", "laboratuvar", "emniyet", "hukuk",
    ),
}


def get_common_tags(lang: str) -> tuple[str, ...]:
    """Return the 200 common tags for `lang`, falling back to English if unknown."""
    key = (lang or "en").strip().lower()
    if key in COMMON_TAGS:
        return COMMON_TAGS[key]
    return COMMON_TAGS["en"]


class SuggestedTagDeck:
    """Non-repeating shuffled deck over the 200 localized common tags."""

    def __init__(self, lang: str, rng: random.Random | None = None):
        self.lang = lang if lang in SUPPORTED_LANGS else "en"
        self._rng = rng or random.Random()
        self._base: tuple[str, ...] = get_common_tags(self.lang)
        self._deck: list[str] = list(self._base)
        self._rng.shuffle(self._deck)
        self._cursor: int = 0

    def next_batch(
        self,
        size: int = DEFAULT_SUGGESTION_BATCH_SIZE,
        exclude: Iterable[str] = (),
        avoid: Iterable[str] = (),
    ) -> list[str]:
        """Return up to `size` fresh tags from the 200-tag pool.

        `exclude` tags (e.g. already chosen by the user) are skipped first,
        and `avoid` tags (e.g. currently displayed batch) are deferred so each
        click on "Change suggestions" visibly rotates to a fresh set.
        """
        target = max(1, min(int(size), len(self._base)))
        excluded_l = {str(t).strip().lower() for t in exclude if str(t).strip()}
        avoided_l = {str(t).strip().lower() for t in avoid if str(t).strip()}

        chosen: list[str] = []
        chosen_l: set[str] = set()

        def _take_from_deck(skip: set[str]) -> None:
            checked = 0
            total = len(self._deck)
            while len(chosen) < target and checked < total:
                if self._cursor >= total:
                    self._rng.shuffle(self._deck)
                    self._cursor = 0
                cand = self._deck[self._cursor]
                self._cursor += 1
                checked += 1
                cl = cand.lower()
                if cl in chosen_l or cl in skip:
                    continue
                chosen.append(cand)
                chosen_l.add(cl)

        # Pass 1: prefer tags neither already selected nor shown in the previous batch
        _take_from_deck(excluded_l | avoided_l)
        # Pass 2: if almost all tags are selected, allow tags from the previous batch (still unselected)
        if len(chosen) < target:
            _take_from_deck(excluded_l)
        # Pass 3: if user selected nearly all 200 tags, fill remaining slots from the full catalog
        if len(chosen) < target:
            _take_from_deck(set())

        return chosen
