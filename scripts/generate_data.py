from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.schemas import InvoiceData
from app.validators import validate_invoice

CLEAN_DIR = ROOT_DIR / "data" / "clean"
GT_DIR = ROOT_DIR / "data" / "ground_truth"
MANIFEST_PATH = ROOT_DIR / "data" / "manifest.json"


# ---------------------------------------------------------------------------
# Realistic Tunisian invoice specifications (20 invoices)
# ---------------------------------------------------------------------------
# Layouts:
#   - 7 french_dominant
#   - 7 arabic_dominant
#   - 6 bilingual_split
# Intentional edge cases (3):
#   - invoice_18: deliberate total_ttc math mismatch (TOTAL_MISMATCH)
#   - invoice_19: invalid Matricule Fiscal TVA code (INVALID_TAX_ID)
#   - invoice_20: subtotal_ht != sum(line_items) (LINE_ITEMS_SUM_MISMATCH)
# ---------------------------------------------------------------------------

INVOICE_SPECS: list[dict[str, Any]] = [
    {
        "id": "invoice_01",
        "layout": "french_dominant",
        "theme": "navy",
        "invoice_number": "FAC-2026-0101",
        "issue_date": "2026-01-14",
        "vendor_name": "Société Carthage Solutions / شركة قرطاج للحلول",
        "vendor_address_fr": "Rue du Lac Léman, Les Berges du Lac 1, 1053 Tunis",
        "vendor_address_ar": "نهج بحيرة ليمان، ضفاف البحيرة 1، 1053 تونس",
        "vendor_tax_id": "1482930/R/A/M/000",
        "client_name_fr": "Banque de Tunisie - Agence Centre",
        "client_name_ar": "بنك تونس - الوكالة المركزية",
        "tva_rate": 0.19,
        "items": [
            ("Développement module facturation / تطوير وحدة الفوترة", 1, 1850.000),
            ("Formation utilisateurs / تكوين المستخدمين", 2, 420.000),
            ("Support annuel / دعم فني سنوي", 1, 650.000),
        ],
    },
    {
        "id": "invoice_02",
        "layout": "french_dominant",
        "theme": "slate",
        "invoice_number": "FAC-2026-0102",
        "issue_date": "2026-01-22",
        "vendor_name": "Huilerie Sfaxienne El Baraka / معصرة البركة بصفاقس",
        "vendor_address_fr": "Route de Gabès Km 4, 3000 Sfax",
        "vendor_address_ar": "طريق قابس كلم 4، 3000 صفاقس",
        "vendor_tax_id": "0945123K/A/M/001",
        "client_name_fr": "Épicerie Fine La Marsa",
        "client_name_ar": "مغازة المرسى للمواد الغذائية",
        "tva_rate": 0.07,
        "items": [
            ("Huile d'olive vierge extra 5L / زيت زيتون بكر ممتاز 5 لتر", 12, 92.500),
            ("Olives de table conditionnées / زيتون مائدة معلب", 20, 14.250),
        ],
    },
    {
        "id": "invoice_03",
        "layout": "french_dominant",
        "theme": "emerald",
        "invoice_number": "FAC-2026-0205",
        "issue_date": "2026-02-03",
        "vendor_name": "Bâtiment & Matériaux du Sahel / مواد البناء بالساحل",
        "vendor_address_fr": "Avenue Habib Bourguiba, 4000 Sousse",
        "vendor_address_ar": "شارع الحبيب بورقيبة، 4000 سوسة",
        "vendor_tax_id": "1156789/H/A/M/000",
        "client_name_fr": "Entreprise Ben Salah Travaux",
        "client_name_ar": "مقاولات بن صالح للأشغال",
        "tva_rate": 0.19,
        "items": [
            ("Ciment Portland CEM II 50kg / إسمنت بورتلاند 50 كغ", 40, 18.750),
            ("Acier torsadé 12mm (barre) / حديد تسليح 12 مم", 25, 29.400),
            ("Transport chantier / نقل إلى الحضيرة", 1, 140.000),
        ],
    },
    {
        "id": "invoice_04",
        "layout": "french_dominant",
        "theme": "navy",
        "invoice_number": "FAC-2026-0218",
        "issue_date": "2026-02-11",
        "vendor_name": "Cabinet Médical Avicenne / مصحة ابن سينا",
        "vendor_address_fr": "Centre Urbain Nord, 1082 Tunis",
        "vendor_address_ar": "المركز العمراني الشمالي، 1082 تونس",
        "vendor_tax_id": "1390452/M/B/P/000",
        "client_name_fr": "Clinique El Amen",
        "client_name_ar": "مصحة الأمان",
        "tva_rate": 0.07,
        "items": [
            ("Équipement diagnostic portable / جهاز تشخيص محمول", 2, 780.000),
            ("Consommables stériles (lot) / مستلزمات طبية معقمة", 5, 64.500),
        ],
    },
    {
        "id": "invoice_05",
        "layout": "french_dominant",
        "theme": "slate",
        "invoice_number": "FAC-2026-0304",
        "issue_date": "2026-03-04",
        "vendor_name": "Tunis Print & Packaging / مطبعة تونس والتغليف",
        "vendor_address_fr": "Zone Industrielle Charguia 2, 2035 Ariana",
        "vendor_address_ar": "المنطقة الصناعية الشرقية 2، 2035 أريانة",
        "vendor_tax_id": "1620481/B/A/M/002",
        "client_name_fr": "Pâtisserie El Bey",
        "client_name_ar": "حلويات الباي",
        "tva_rate": 0.19,
        "items": [
            ("Boîtes carton personnalisées / علب كرتونية مطبوعة", 500, 1.350),
            ("Étiquettes adhésives rouleau / ملصقات لاصقة", 10, 48.000),
        ],
    },
    {
        "id": "invoice_06",
        "layout": "french_dominant",
        "theme": "emerald",
        "invoice_number": "FAC-2026-0319",
        "issue_date": "2026-03-19",
        "vendor_name": "Maghreb Solar Energy / الطاقة الشمسية المغاربية",
        "vendor_address_fr": "Avenue de la Liberté, 8000 Nabeul",
        "vendor_address_ar": "شارع الحرية، 8000 نابل",
        "vendor_tax_id": "1734890P/A/M/000",
        "client_name_fr": "Domaine Agricole Cap Bon",
        "client_name_ar": "ضيعة الوطن القبلي الفلاحية",
        "tva_rate": 0.13,
        "items": [
            ("Panneau photovoltaïque 550W / لوح شمسي 550 واط", 6, 460.000),
            ("Onduleur hybride 5kVA / محول طاقة هجين", 1, 2150.000),
            ("Câblage & pose / أسلاك وتركيب", 1, 380.000),
        ],
    },
    {
        "id": "invoice_07",
        "layout": "arabic_dominant",
        "theme": "navy",
        "invoice_number": "2026-0401-FA",
        "issue_date": "2026-04-02",
        "vendor_name": "شركة النور للتجهيزات المكتبية",
        "vendor_address_fr": "Avenue Mohamed V, 1002 Tunis",
        "vendor_address_ar": "شارع محمد الخامس، 1002 تونس",
        "vendor_tax_id": "1548291/C/A/M/000",
        "client_name_fr": "Bureau d'Études Horizon",
        "client_name_ar": "مكتب الدراسات أفق",
        "tva_rate": 0.19,
        "items": [
            ("مكتب إداري خشب زان", 3, 620.000),
            ("كرسي دوار مريح", 4, 245.000),
            ("ورق طباعة A4 (صندوق)", 10, 52.500),
        ],
    },
    {
        "id": "invoice_08",
        "layout": "arabic_dominant",
        "theme": "emerald",
        "invoice_number": "2026-0412-FA",
        "issue_date": "2026-04-12",
        "vendor_name": "مؤسسة الجنوب للنقل واللوجستيك",
        "vendor_address_fr": "Route de Médenine, 6000 Gabès",
        "vendor_address_ar": "طريق مدنين، 6000 قابس",
        "vendor_tax_id": "0891234/D/A/C/000",
        "client_name_fr": "Compagnie Chimique Tunisienne",
        "client_name_ar": "الشركة التونسية للكيمياء",
        "tva_rate": 0.13,
        "items": [
            ("نقل بضائع صفاقس - تونس", 2, 540.000),
            ("تخزين ومناولة بالمستودع", 1, 210.000),
        ],
    },
    {
        "id": "invoice_09",
        "layout": "arabic_dominant",
        "theme": "slate",
        "invoice_number": "2026-0428-FA",
        "issue_date": "2026-04-28",
        "vendor_name": "شركة المتوسط للنسيج والخياطة",
        "vendor_address_fr": "Zone Industrielle Ksar Hellal, 5070 Monastir",
        "vendor_address_ar": "المنطقة الصناعية قصر هلال، 5070 المنستير",
        "vendor_tax_id": "1267845/F/D/M/000",
        "client_name_fr": "Boutique El Medina",
        "client_name_ar": "محلات المدينة للملابس",
        "tva_rate": 0.19,
        "items": [
            ("أقمصة قطنية رجالية", 50, 28.500),
            ("سراويل عمل مهنية", 30, 42.000),
        ],
    },
    {
        "id": "invoice_10",
        "layout": "arabic_dominant",
        "theme": "navy",
        "invoice_number": "2026-0507-FA",
        "issue_date": "2026-05-07",
        "vendor_name": "مخبز وحلويات الياسمين",
        "vendor_address_fr": "Rue Ibn Khaldoun, 4000 Sousse",
        "vendor_address_ar": "نهج ابن خلدون، 4000 سوسة",
        "vendor_tax_id": "1823409/G/P/C/000",
        "client_name_fr": "Hôtel Riadh Palms",
        "client_name_ar": "نزل رياض النخيل",
        "tva_rate": 0.07,
        "items": [
            ("حلويات تقليدية تونسية (كغ)", 15, 58.000),
            ("فطائر وخبز خاص للمناسبات", 20, 12.500),
        ],
    },
    {
        "id": "invoice_11",
        "layout": "arabic_dominant",
        "theme": "emerald",
        "invoice_number": "2026-0519-FA",
        "issue_date": "2026-05-19",
        "vendor_name": "تونس للبرمجيات والشبكات",
        "vendor_address_fr": "Technopole El Ghazala, 2088 Ariana",
        "vendor_address_ar": "القطب التكنولوجي الغزالة، 2088 أريانة",
        "vendor_tax_id": "1445012W/A/M/000",
        "client_name_fr": "Assurances El Wifak",
        "client_name_ar": "تأمينات الوفاق",
        "tva_rate": 0.19,
        "items": [
            ("تركيب شبكة ألياف بصرية", 1, 1450.000),
            ("موزع شبكة Cisco 24 منفذ", 2, 890.000),
            ("عقد صيانة ربع سنوي", 1, 350.000),
        ],
    },
    {
        "id": "invoice_12",
        "layout": "arabic_dominant",
        "theme": "slate",
        "invoice_number": "2026-0603-FA",
        "issue_date": "2026-06-03",
        "vendor_name": "الشركة الفلاحية الخضراء",
        "vendor_address_fr": "Avenue Farhat Hached, 7000 Bizerte",
        "vendor_address_ar": "شارع فرحات حشاد، 7000 بنزرت",
        "vendor_tax_id": "1098765/J/N/P/001",
        "client_name_fr": "Coopérative El Khair",
        "client_name_ar": "التعاونية الفلاحية الخير",
        "tva_rate": 0.07,
        "items": [
            ("بذور قمح صلب ممتازة (قنطار)", 8, 165.000),
            ("أسمدة عضوية طبيعية (كيس)", 15, 44.000),
        ],
    },
    {
        "id": "invoice_13",
        "layout": "bilingual_split",
        "theme": "navy",
        "invoice_number": "FAC-2026-0614",
        "issue_date": "2026-06-14",
        "vendor_name": "Tunisie Électronique / تونس للإلكترونيات",
        "vendor_address_fr": "Rue de la République, 3000 Sfax",
        "vendor_address_ar": "نهج الجمهورية، 3000 صفاقس",
        "vendor_tax_id": "1598342/L/A/M/000",
        "client_name_fr": "Lycée Pilote de Sfax",
        "client_name_ar": "المعهد النموذجي بصفاقس",
        "tva_rate": 0.19,
        "items": [
            ("Vidéoprojecteur HD / جهاز عرض رقمي", 2, 1320.000),
            ("Écran de projection mural / شاشة عرض جدارية", 2, 260.000),
        ],
    },
    {
        "id": "invoice_14",
        "layout": "bilingual_split",
        "theme": "emerald",
        "invoice_number": "FAC-2026-0701",
        "issue_date": "2026-07-01",
        "vendor_name": "Garage Auto Express / ورشة أوتو إكسبريس",
        "vendor_address_fr": "Route de la Marsa Km 10, 2070 Tunis",
        "vendor_address_ar": "طريق المرسى كلم 10، 2070 تونس",
        "vendor_tax_id": "1312098/N/A/C/000",
        "client_name_fr": "Société Rent Car Tunisie",
        "client_name_ar": "شركة كراء السيارات تونس",
        "tva_rate": 0.19,
        "items": [
            ("Vidange complète & filtres / تغيير الزيت والمصافي", 4, 145.000),
            ("Jeu de plaquettes frein / صفائح فرامل", 2, 118.500),
            ("Main d'œuvre mécanique / يد عاملة ميكانيكية", 3, 65.000),
        ],
    },
    {
        "id": "invoice_15",
        "layout": "bilingual_split",
        "theme": "slate",
        "invoice_number": "FAC-2026-0720",
        "issue_date": "2026-07-20",
        "vendor_name": "Cabinet Conseil Zitouna / مكتب استشارات الزيتونة",
        "vendor_address_fr": "Les Berges du Lac 2, 1053 Tunis",
        "vendor_address_ar": "ضفاف البحيرة 2، 1053 تونس",
        "vendor_tax_id": "1674520/P/A/E/000",
        "client_name_fr": "Groupe Industriel Atlas",
        "client_name_ar": "مجموعة أطلس الصناعية",
        "tva_rate": 0.13,
        "items": [
            ("Audit fiscal annuel / تدقيق جبائي سنوي", 1, 2400.000),
            ("Rédaction rapport bilingue / إعداد تقرير ثنائي اللغة", 1, 650.000),
        ],
    },
    {
        "id": "invoice_16",
        "layout": "bilingual_split",
        "theme": "navy",
        "invoice_number": "FAC-2026-0808",
        "issue_date": "2026-08-08",
        "vendor_name": "Sousse Froid & Climatisation / سوسة للتبريد والتكييف",
        "vendor_address_fr": "Boulevard 14 Janvier, 4011 Hammam Sousse",
        "vendor_address_ar": "شارع 14 جانفي، 4011 حمام سوسة",
        "vendor_tax_id": "1409821/Q/A/M/000",
        "client_name_fr": "Restaurant Le Pirée",
        "client_name_ar": "مطعم الميناء",
        "tva_rate": 0.19,
        "items": [
            ("Climatiseur Split 18000 BTU / مكيف هواء 18000 وحدة", 2, 1790.000),
            ("Installation & mise en service / تركيب وتشغيل", 2, 180.000),
        ],
    },
    {
        "id": "invoice_17",
        "layout": "bilingual_split",
        "theme": "emerald",
        "invoice_number": "FAC-2026-0825",
        "issue_date": "2026-08-25",
        "vendor_name": "Librairie Al Kitab / مكتبة الكتاب",
        "vendor_address_fr": "Avenue de France, 1000 Tunis",
        "vendor_address_ar": "شارع فرنسا، 1000 تونس",
        "vendor_tax_id": "0782341/T/B/C/000",
        "client_name_fr": "Institut Supérieur de Gestion",
        "client_name_ar": "المعهد العالي للتصرف",
        "tva_rate": 0.07,
        "items": [
            ("Ouvrages universitaires économie / كتب جامعية في الاقتصاد", 18, 36.500),
            ("Dictionnaires bilingues Arabe-Français / قواميس عربي فرنسي", 10, 48.000),
        ],
    },
    # --- Intentional Edge Cases (3) ---
    {
        "id": "invoice_18",
        "layout": "french_dominant",
        "theme": "slate",
        "invoice_number": "FAC-2026-0903",
        "issue_date": "2026-09-03",
        "vendor_name": "Délice Distribution Tunisie / توزيع ديليس تونس",
        "vendor_address_fr": "Zone Industrielle Ben Arous, 2013 Ben Arous",
        "vendor_address_ar": "المنطقة الصناعية ببن عروس، 2013 بن عروس",
        "vendor_tax_id": "1512904/V/A/M/000",
        "client_name_fr": "Supermarché El Medina",
        "client_name_ar": "مغازة المدينة الكبرى",
        "tva_rate": 0.19,
        "items": [
            ("Boissons lactées (palette) / مشروبات حليب", 4, 310.000),
            ("Jus naturels assortis / عصائر طبيعية متنوعة", 6, 185.000),
        ],
        "edge_case": {
            "type": "total_ttc_mismatch",
            "description": "total_ttc is inflated by +10.000 TND compared to subtotal_ht + tax_tva",
            "expected_codes": ["TOTAL_MISMATCH"],
            "total_ttc_delta": 10.000,
        },
    },
    {
        "id": "invoice_19",
        "layout": "arabic_dominant",
        "theme": "navy",
        "invoice_number": "2026-0915-FA",
        "issue_date": "2026-09-15",
        "vendor_name": "شركة الأمل للتجارة العامة",
        "vendor_address_fr": "Rue de Kairouan, 3000 Sfax",
        "vendor_address_ar": "نهج القيروان، 3000 صفاقس",
        # Invalid TVA code 'Z' (must be in A/B/P/D/N)
        "vendor_tax_id": "1458920/X/Z/M/000",
        "client_name_fr": "Société Moderne Sfax",
        "client_name_ar": "الشركة الحديثة بصفاقس",
        "tva_rate": 0.19,
        "items": [
            ("مستلزمات كهربائية صناعية", 5, 190.000),
            ("كابلات نحاسية معزولة (لفة)", 3, 275.000),
        ],
        "edge_case": {
            "type": "invalid_matricule_fiscal",
            "description": "vendor_tax_id has invalid TVA code 'Z' (not in A/B/P/D/N)",
            "expected_codes": ["INVALID_TAX_ID"],
        },
    },
    {
        "id": "invoice_20",
        "layout": "bilingual_split",
        "theme": "emerald",
        "invoice_number": "FAC-2026-1002",
        "issue_date": "2026-10-02",
        "vendor_name": "Tunisie Sécurité Incendie / تونس للسلامة من الحرائق",
        "vendor_address_fr": "Avenue de Carthage, 1001 Tunis",
        "vendor_address_ar": "شارع قرطاج، 1001 تونس",
        "vendor_tax_id": "1663410/Y/A/M/000",
        "client_name_fr": "Immeuble Les Jasmins",
        "client_name_ar": "عمارة الياسمين",
        "tva_rate": 0.19,
        "items": [
            ("Extincteur CO2 5kg / مطفأة حريق 5 كغ", 4, 165.000),
            ("Maintenance annuelle alarme / صيانة سنوية لجهاز الإنذار", 1, 240.000),
        ],
        "edge_case": {
            "type": "subtotal_ht_mismatch",
            "description": "subtotal_ht differs from sum of line_items by +5.000 TND",
            "expected_codes": ["LINE_ITEMS_SUM_MISMATCH"],
            "subtotal_ht_delta": 5.000,
        },
    },
]

THEMES: dict[str, dict[str, str]] = {
    "navy": {"primary": "#16324f", "accent": "#2b5b84", "tint": "#f0f5fa"},
    "emerald": {"primary": "#14453d", "accent": "#236b5e", "tint": "#eff7f5"},
    "slate": {"primary": "#2d3436", "accent": "#576574", "tint": "#f4f6f7"},
}


def build_invoice_payload(spec: dict[str, Any]) -> dict[str, Any]:
    """Compute line items, HT, TVA, TTC and construct an InvoiceData-compatible dict."""
    line_items = []
    for desc, qty, unit_price in spec["items"]:
        line_total = round(qty * unit_price, 3)
        line_items.append(
            {
                "description": desc,
                "quantity": float(qty),
                "unit_price": round(unit_price, 3),
                "line_total": line_total,
            }
        )

    edge = spec.get("edge_case") or {}
    subtotal_ht = round(sum(item["line_total"] for item in line_items), 3)
    if "subtotal_ht_delta" in edge:
        subtotal_ht = round(subtotal_ht + edge["subtotal_ht_delta"], 3)

    tax_tva = round(subtotal_ht * spec["tva_rate"], 3)
    total_ttc = round(subtotal_ht + tax_tva, 3)
    if "total_ttc_delta" in edge:
        total_ttc = round(total_ttc + edge["total_ttc_delta"], 3)

    return {
        "invoice_number": spec["invoice_number"],
        "issue_date": spec["issue_date"],
        "vendor_name": spec["vendor_name"],
        "vendor_tax_id": spec["vendor_tax_id"],
        "currency": "TND",
        "line_items": line_items,
        "subtotal_ht": subtotal_ht,
        "tax_tva": tax_tva,
        "total_ttc": total_ttc,
    }


def _fmt_tnd(amount: float) -> str:
    return f"{amount:,.3f}".replace(",", " ")


def render_invoice_html(spec: dict[str, Any], data: dict[str, Any]) -> str:
    """Render an authentic Arabic/French Tunisian invoice HTML document."""
    layout = spec["layout"]
    theme = THEMES[spec["theme"]]
    tva_pct = round(spec["tva_rate"] * 100)

    common_head = f"""
    <meta charset="utf-8" />
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link href="https://fonts.googleapis.com/css2?family=Amiri:wght@400;700&family=Cairo:wght@400;600;700&display=swap" rel="stylesheet" />
    <style>
      * {{ box-sizing: border-box; }}
      body {{
        margin: 0;
        padding: 36px;
        background: #ffffff;
        color: #1f2933;
        font-family: 'Cairo', 'Amiri', 'Segoe UI', 'Tahoma', 'Arial', sans-serif;
        font-size: 14px;
        line-height: 1.5;
      }}
      .page {{
        width: 820px;
        margin: 0 auto;
        border: 1px solid #d9e2ec;
        padding: 34px 38px;
        background: #ffffff;
      }}
      .header {{
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        border-bottom: 3px solid {theme["primary"]};
        padding-bottom: 18px;
        margin-bottom: 22px;
        gap: 20px;
      }}
      .brand-title {{
        font-size: 20px;
        font-weight: 700;
        color: {theme["primary"]};
        margin: 0 0 4px 0;
      }}
      .muted {{ color: #52606d; font-size: 13px; margin: 2px 0; }}
      .doc-badge {{
        background: {theme["primary"]};
        color: #ffffff;
        padding: 10px 18px;
        border-radius: 4px;
        text-align: center;
        min-width: 210px;
      }}
      .doc-badge h1 {{
        margin: 0;
        font-size: 19px;
        letter-spacing: 0.4px;
      }}
      .doc-badge .sub {{
        font-size: 13px;
        opacity: 0.92;
        margin-top: 2px;
      }}
      .meta-grid {{
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 18px;
        margin-bottom: 22px;
      }}
      .card {{
        background: {theme["tint"]};
        border-inline-start: 4px solid {theme["accent"]};
        padding: 12px 16px;
        border-radius: 3px;
      }}
      .card h3 {{
        margin: 0 0 6px 0;
        font-size: 13px;
        color: {theme["primary"]};
        text-transform: uppercase;
      }}
      .kv {{ margin: 3px 0; font-size: 13.5px; }}
      .mono {{ font-family: 'Consolas', 'Courier New', monospace; font-weight: 600; unicode-bidi: isolate; }}
      .ltr {{ direction: ltr; unicode-bidi: isolate; display: inline-block; }}
      table {{
        width: 100%;
        border-collapse: collapse;
        margin: 18px 0 22px 0;
      }}
      th {{
        background: {theme["primary"]};
        color: #ffffff;
        padding: 10px 12px;
        font-weight: 600;
        font-size: 13px;
      }}
      td {{
        padding: 10px 12px;
        border-bottom: 1px solid #d9e2ec;
        font-size: 13.5px;
      }}
      tr:nth-child(even) td {{ background: #fafbfd; }}
      .num {{ text-align: end; font-variant-numeric: tabular-nums; white-space: nowrap; }}
      .totals-wrap {{
        display: flex;
        justify-content: flex-end;
        margin-top: 8px;
      }}
      .totals-box {{
        width: 390px;
        border: 1px solid #cbd2d9;
        border-radius: 4px;
        overflow: hidden;
      }}
      .totals-row {{
        display: flex;
        justify-content: space-between;
        gap: 16px;
        padding: 8px 14px;
        border-bottom: 1px solid #e4e7eb;
        font-size: 13.5px;
      }}
      .totals-row.grand {{
        background: {theme["primary"]};
        color: #ffffff;
        font-weight: 700;
        font-size: 15.5px;
        border-bottom: none;
      }}
      .footer {{
        margin-top: 28px;
        padding-top: 14px;
        border-top: 1px dashed #bcccdc;
        display: flex;
        justify-content: space-between;
        align-items: flex-end;
        font-size: 12.5px;
        color: #52606d;
      }}
      .stamp {{
        border: 2px solid {theme["accent"]};
        color: {theme["accent"]};
        padding: 6px 14px;
        border-radius: 4px;
        font-weight: 700;
        font-size: 12px;
        transform: rotate(-3deg);
      }}
    </style>
    """

    rows_html = ""
    for item in data["line_items"]:
        rows_html += f"""
        <tr>
          <td>{item["description"]}</td>
          <td class="num"><span class="ltr">{item["quantity"]:g}</span></td>
          <td class="num"><span class="ltr">{_fmt_tnd(item["unit_price"])} TND</span></td>
          <td class="num"><span class="ltr">{_fmt_tnd(item["line_total"])} TND</span></td>
        </tr>
        """

    if layout == "french_dominant":
        return f"""<!DOCTYPE html>
<html lang="fr" dir="ltr">
<head>{common_head}</head>
<body>
  <div class="page">
    <div class="header">
      <div>
        <div class="brand-title">{data["vendor_name"]}</div>
        <div class="muted">{spec["vendor_address_fr"]}</div>
        <div class="muted" dir="rtl">{spec["vendor_address_ar"]}</div>
        <div class="kv"><strong>Matricule Fiscal / <span dir="rtl">المعرف الجبائي</span>:</strong> <span class="mono ltr">{data["vendor_tax_id"]}</span></div>
      </div>
      <div class="doc-badge">
        <h1>FACTURE / فاتورة</h1>
        <div class="sub">N° {data["invoice_number"]}</div>
      </div>
    </div>

    <div class="meta-grid">
      <div class="card">
        <h3>Client / الحريف</h3>
        <div class="kv"><strong>{spec["client_name_fr"]}</strong></div>
        <div class="muted" dir="rtl">{spec["client_name_ar"]}</div>
      </div>
      <div class="card">
        <h3>Détails Facture / بيانات الفاتورة</h3>
        <div class="kv"><strong>Date d'émission:</strong> {data["issue_date"]}</div>
        <div class="kv"><strong>Devise / العملة:</strong> {data["currency"]}</div>
      </div>
    </div>

    <table>
      <thead>
        <tr>
          <th style="text-align:left">Désignation / البيان</th>
          <th class="num">Qté</th>
          <th class="num">P.U. HT</th>
          <th class="num">Total HT</th>
        </tr>
      </thead>
      <tbody>{rows_html}</tbody>
    </table>

    <div class="totals-wrap">
      <div class="totals-box">
        <div class="totals-row"><span>Total Hors Taxe (HT)</span><span>{_fmt_tnd(data["subtotal_ht"])} {data["currency"]}</span></div>
        <div class="totals-row"><span>TVA ({tva_pct}%)</span><span>{_fmt_tnd(data["tax_tva"])} {data["currency"]}</span></div>
        <div class="totals-row grand"><span>Net à Payer (TTC)</span><span>{_fmt_tnd(data["total_ttc"])} {data["currency"]}</span></div>
      </div>
    </div>

    <div class="footer">
      <div>
        <div>Arrêtée la présente facture à la somme de <span class="ltr">{_fmt_tnd(data["total_ttc"])} {data["currency"]}</span>.</div>
        <div dir="rtl">حررت هذه الفاتورة بمبلغ جملي قدره <span class="ltr">{_fmt_tnd(data["total_ttc"])}</span> دينار تونسي</div>
      </div>
      <div class="stamp">TUNISIE • TND • TVA {tva_pct}%</div>
    </div>
  </div>
</body>
</html>"""

    if layout == "arabic_dominant":
        return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>{common_head}</head>
<body>
  <div class="page">
    <div class="header">
      <div>
        <div class="brand-title">{data["vendor_name"]}</div>
        <div class="muted">{spec["vendor_address_ar"]}</div>
        <div class="muted" dir="ltr" style="text-align:right">{spec["vendor_address_fr"]}</div>
        <div class="kv"><strong>المعرف الجبائي (<span class="ltr">Matricule Fiscal</span>):</strong> <span class="mono ltr">{data["vendor_tax_id"]}</span></div>
      </div>
      <div class="doc-badge">
        <h1>فاتورة • FACTURE</h1>
        <div class="sub" dir="ltr">N° {data["invoice_number"]}</div>
      </div>
    </div>

    <div class="meta-grid">
      <div class="card">
        <h3>الحريف / <span class="ltr">Client</span></h3>
        <div class="kv"><strong>{spec["client_name_ar"]}</strong></div>
        <div class="muted" dir="ltr" style="text-align:right">{spec["client_name_fr"]}</div>
      </div>
      <div class="card">
        <h3>معطيات الفاتورة</h3>
        <div class="kv"><strong>تاريخ الإصدار:</strong> <span class="ltr">{data["issue_date"]}</span></div>
        <div class="kv"><strong>العملة:</strong> <span class="ltr">{data["currency"]}</span></div>
      </div>
    </div>

    <table>
      <thead>
        <tr>
          <th style="text-align:right">البيان / الوصف</th>
          <th class="num">الكمية</th>
          <th class="num">سعر الوحدة (HT)</th>
          <th class="num">المجموع (HT)</th>
        </tr>
      </thead>
      <tbody>{rows_html}</tbody>
    </table>

    <div class="totals-wrap">
      <div class="totals-box">
        <div class="totals-row"><span>المجموع دون أداء (HT)</span><span class="ltr">{_fmt_tnd(data["subtotal_ht"])} {data["currency"]}</span></div>
        <div class="totals-row"><span>الأداء على القيمة المضافة (<span class="ltr">TVA {tva_pct}%</span>)</span><span class="ltr">{_fmt_tnd(data["tax_tva"])} {data["currency"]}</span></div>
        <div class="totals-row grand"><span>المبلغ الجملي المستوجب (TTC)</span><span class="ltr">{_fmt_tnd(data["total_ttc"])} {data["currency"]}</span></div>
      </div>
    </div>

    <div class="footer">
      <div>
        <div>أوقفت هذه الفاتورة على مبلغ <span class="ltr">{_fmt_tnd(data["total_ttc"])}</span> دينار تونسي (<span class="ltr">{data["currency"]}</span>).</div>
        <div class="muted" dir="ltr" style="text-align:right">Payable en TND • TVA {tva_pct}% incluse</div>
      </div>
      <div class="stamp">ختم المزود • CACHET</div>
    </div>
  </div>
</body>
</html>"""

    # bilingual_split: French + Arabic side-by-side labels
    return f"""<!DOCTYPE html>
<html lang="fr" dir="ltr">
<head>{common_head}</head>
<body>
  <div class="page">
    <div class="header">
      <div>
        <div class="brand-title">{data["vendor_name"]}</div>
        <div class="muted">{spec["vendor_address_fr"]}</div>
        <div class="muted" dir="rtl">{spec["vendor_address_ar"]}</div>
        <div class="kv"><strong>Matricule Fiscal / <span dir="rtl">المعرف الجبائي</span>:</strong> <span class="mono ltr">{data["vendor_tax_id"]}</span></div>
      </div>
      <div class="doc-badge">
        <h1>FACTURE | فاتورة</h1>
        <div class="sub">N° / عدد {data["invoice_number"]}</div>
      </div>
    </div>

    <div class="meta-grid">
      <div class="card">
        <h3>Client | الحريف</h3>
        <div class="kv"><strong>{spec["client_name_fr"]}</strong></div>
        <div class="kv" dir="rtl">{spec["client_name_ar"]}</div>
      </div>
      <div class="card">
        <h3>Informations | البيانات</h3>
        <div class="kv"><strong>Date / التاريخ:</strong> {data["issue_date"]}</div>
        <div class="kv"><strong>Devise / العملة:</strong> {data["currency"]}</div>
      </div>
    </div>

    <table>
      <thead>
        <tr>
          <th style="text-align:left">Désignation / البيان</th>
          <th class="num">Qté / الكمية</th>
          <th class="num">P.U HT / السعر</th>
          <th class="num">Total HT / المجموع</th>
        </tr>
      </thead>
      <tbody>{rows_html}</tbody>
    </table>

    <div class="totals-wrap">
      <div class="totals-box" style="width: 390px;">
        <div class="totals-row"><span>Sous-total HT / المجموع دون أداء</span><span>{_fmt_tnd(data["subtotal_ht"])} {data["currency"]}</span></div>
        <div class="totals-row"><span>TVA {tva_pct}% / الأداء على القيمة المضافة</span><span>{_fmt_tnd(data["tax_tva"])} {data["currency"]}</span></div>
        <div class="totals-row grand"><span>Total TTC / المبلغ الجملي</span><span>{_fmt_tnd(data["total_ttc"])} {data["currency"]}</span></div>
      </div>
    </div>

    <div class="footer">
      <div>
        <div>Facture établie conformément à la législation tunisienne.</div>
        <div dir="rtl">فاتورة محررة طبقا للتشريع الجبائي التونسي</div>
      </div>
      <div class="stamp">VALIDÉ / مصادق عليه</div>
    </div>
  </div>
</body>
</html>"""


def main() -> None:
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    GT_DIR.mkdir(parents=True, exist_ok=True)

    manifest_entries: list[dict[str, Any]] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 920, "height": 1200}, device_scale_factor=2)

        for spec in INVOICE_SPECS:
            payload = build_invoice_payload(spec)
            # Validate ground truth against Pydantic InvoiceData schema
            model = InvoiceData(**payload)
            flags = validate_invoice(model)

            edge = spec.get("edge_case")
            actual_codes = [f.code for f in flags]
            if edge:
                expected_codes = edge["expected_codes"]
                if set(actual_codes) != set(expected_codes):
                    raise RuntimeError(
                        f"{spec['id']} expected validation flags {expected_codes}, got {actual_codes}"
                    )
            elif flags:
                raise RuntimeError(f"{spec['id']} unexpectedly failed validation: {actual_codes}")

            html = render_invoice_html(spec, payload)
            # Wait for DOM + allow Google Fonts to load briefly without blocking offline runs
            page.set_content(html, wait_until="load", timeout=10000)
            page.evaluate(
                "Promise.race([document.fonts.ready, new Promise(r => setTimeout(r, 1500))])"
            )

            img_path = CLEAN_DIR / f"{spec['id']}.png"
            gt_path = GT_DIR / f"{spec['id']}.json"

            page.locator(".page").screenshot(path=str(img_path))
            gt_path.write_text(model.model_dump_json(indent=2), encoding="utf-8")

            manifest_entries.append(
                {
                    "id": spec["id"],
                    "layout": spec["layout"],
                    "clean_image": str(img_path.relative_to(ROOT_DIR)).replace("\\", "/"),
                    "ground_truth": str(gt_path.relative_to(ROOT_DIR)).replace("\\", "/"),
                    "is_edge_case": bool(edge),
                    "edge_case_type": edge["type"] if edge else None,
                    "edge_case_description": edge["description"] if edge else None,
                    "expected_validation_codes": actual_codes,
                }
            )
            print(f"Generated {spec['id']} ({spec['layout']}, flags={actual_codes})")

        browser.close()

    MANIFEST_PATH.write_text(
        json.dumps({"count": len(manifest_entries), "invoices": manifest_entries}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Wrote manifest with {len(manifest_entries)} invoices to {MANIFEST_PATH}")


if __name__ == "__main__":
    main()
