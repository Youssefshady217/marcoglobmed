
import streamlit as st
import pdfplumber
import pandas as pd
from io import BytesIO
from fpdf import FPDF
import arabic_reshaper
from bidi.algorithm import get_display
import unicodedata
import re
import os


# ==========================================
# إعداد الصفحة
# ==========================================

st.set_page_config(
    page_title="صيدلية د/ماركو",
    layout="centered"
)


# ==========================================
# إعدادات الصيدلية
# ==========================================

VALID_USERNAME = "romany"
VALID_PASSWORD = "1122"


def reshape_arabic(text):
    text = str(text)
    reshaped_text = arabic_reshaper.reshape(text)
    return get_display(reshaped_text)


# ==========================================
# تسجيل الدخول
# ==========================================

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False

if not st.session_state.logged_in:

    st.title("🔐 تسجيل الدخول")

    with st.form("login_form"):

        username = st.text_input("اسم المستخدم")
        password = st.text_input("كلمة المرور", type="password")

        login = st.form_submit_button("دخول")

        if login:

            if username == VALID_USERNAME and password == VALID_PASSWORD:

                st.session_state.logged_in = True
                st.success("✅ تم تسجيل الدخول بنجاح")
                st.rerun()

            else:
                st.error("❌ اسم المستخدم أو كلمة المرور غير صحيحة")

    st.stop()


# ==========================================
# الصفحة الرئيسية
# ==========================================

st.title("صيدلية د/ ماركو عاطف")

uploaded_file = st.file_uploader(
    "📤 ارفع ملف PDF يحتوي على جدول",
    type=["pdf"]
)


# ==========================================
# استخراج النص من PDF
# ==========================================

if uploaded_file:

    try:

        with pdfplumber.open(uploaded_file) as pdf:

            full_text = ""

            for page in pdf.pages:

                page_text = page.extract_text()

                if page_text:
                    full_text += page_text + "\n"

    except Exception as e:

        st.error(f"حدث خطأ أثناء قراءة ملف PDF: {e}")
        st.stop()


    if not full_text.strip():

        st.error(
            "لم يتم العثور على نص داخل الملف. "
            "قد يكون الملف عبارة عن صور ويحتاج إلى OCR."
        )
        st.stop()


    # ==========================================
    # استخراج اسم العميل والتاريخ
    # ==========================================

    client_name = ""
    dispensed_date = ""

    lines = full_text.splitlines()

    for line in lines:

        # اسم العميل فقط وليس Principal Name
        name_match = re.search(
            r"^\s*Name\s*:\s*(.+)$",
            line,
            re.IGNORECASE
        )

        if name_match:
            client_name = name_match.group(1).strip()

        date_match = re.search(
            r"Transaction Date\s*:\s*(\d{2}/\d{2}/\d{4})",
            line,
            re.IGNORECASE
        )

        if date_match:
            dispensed_date = date_match.group(1)


    # ==========================================
    # استخراج الأصناف
    # ==========================================

    med_list = []
    seen_numbers = set()

    for i in range(len(lines) - 1):

        combined_line = (
            lines[i].strip()
            + " "
            + lines[i + 1].strip()
        )

        # ==========================================
        # التعرف على رقم الصنف
        # يدعم 1- و PHARMACY 1-
        # ==========================================

        match_number = re.search(
            r"(?:PHARMACY\s+)?(\d+)-\s",
            combined_line,
            re.IGNORECASE
        )

        if not match_number:
            continue

        num = match_number.group(1)

        if num in seen_numbers:
            continue


        # ==========================================
        # استخراج اسم الدواء
        # ==========================================

        match = re.search(
            r"(?:PHARMACY\s+)?\d+-\s(.*?)(?:/|\s/\s|\s/\S)",
            combined_line,
            re.IGNORECASE
        )

        if match:

            med_name = match.group(1).strip()

        else:

            match_alt = re.search(
                r"(?:PHARMACY\s+)?\d+-\s(.*?)(\d+\s|EGP|Box|time|ml|MG)",
                combined_line,
                re.IGNORECASE
            )

            if match_alt:

                med_name = match_alt.group(1).strip()

            else:

                match_basic = re.search(
                    r"(?:PHARMACY\s+)?\d+-\s(.*)",
                    combined_line,
                    re.IGNORECASE
                )

                if match_basic:
                    med_name = match_basic.group(1).strip()

                else:
                    continue


        # تنظيف المسافات في اسم الدواء
        med_name = re.sub(r"\s+", " ", med_name)


        # ==========================================
        # استخراج السعر والكمية
        # ==========================================

        qty = 0.0
        unit_price = 0.0


        # ==========================================
        # أولاً: تجربة تنسيق الفاتورة الجديدة
        #
        # EGP 87.000 Box 1 87.000 Box 1 87.000
        #
        # المجموعة الأولى = سعر الوحدة
        # المجموعة الثانية = الكمية المطالب بها
        # المجموعة الثالثة = الكمية المعتمدة
        # ==========================================

        new_format_match = re.search(
            r"EGP\s*([\d,]+\.\d+)"
            r"\s+Box\s+(\d+)"
            r"\s+[\d,]+\.\d+"
            r"\s+Box\s+(\d+)"
            r"\s+[\d,]+\.\d+",
            combined_line,
            re.IGNORECASE
        )

        if new_format_match:

            unit_price = float(
                new_format_match.group(1).replace(",", "")
            )

            # استخدام الكمية المعتمدة
            qty = float(
                new_format_match.group(3)
            )


        else:

            # ==========================================
            # ثانياً: استخدام طريقة الكود القديم
            #
            # 25.000 Box 1 EGP 25.000 1 25.000
            #
            # ==========================================

            qty_match = re.search(
                r"EGP\s+\d+\.\d+\s+(\d+)",
                combined_line
            )

            price_match = re.search(
                r"(\d+\.\d+)\s+"
                r"(Box|Strip|Amp|Sach|Film|Vial|Tab|"
                r"Sachets|sachets|Cart|Orod)",
                combined_line,
                re.IGNORECASE
            )

            qty = (
                float(qty_match.group(1))
                if qty_match else 0.0
            )

            unit_price = (
                float(price_match.group(1))
                if price_match else 0.0
            )


        # ==========================================
        # إضافة الصنف بعد نجاح الاستخراج فقط
        # ==========================================

        if qty > 0 and unit_price > 0:

            total_price = round(
                qty * unit_price,
                2
            )

            med_list.append({

                "اسم الصنف": med_name,
                "الكمية": qty,
                "سعر الوحدة": unit_price,
                "سعر الكمية": total_price

            })

            # تسجيل الرقم بعد نجاح الاستخراج
            seen_numbers.add(num)


    # ==========================================
    # عرض النتائج
    # ==========================================

    if med_list:

        df = pd.DataFrame(med_list)

        st.success(
            f"تم التعرف على {len(med_list)} أصناف بنجاح"
        )

        st.subheader(
            "📋 جدول الأدوية المستخرجة (قابل للتعديل):"
        )

        edited_df = st.data_editor(
            df,
            column_config={

                "اسم الصنف": st.column_config.TextColumn(
                    "اسم الصنف"
                ),

                "الكمية": st.column_config.NumberColumn(
                    "الكمية",
                    min_value=0,
                    step=1
                ),

                "سعر الوحدة": st.column_config.NumberColumn(
                    "سعر الوحدة",
                    min_value=0.0,
                    format="%.2f"
                ),

                "سعر الكمية": st.column_config.NumberColumn(
                    "سعر الكمية",
                    format="%.2f"
                )

            },
            num_rows="fixed",
            use_container_width=True
        )


        # ==========================================
        # إعادة حساب الإجمالي بعد التعديل
        # ==========================================

        edited_df["سعر الكمية"] = (
            edited_df["الكمية"] *
            edited_df["سعر الوحدة"]
        ).round(2)


        # ==========================================
        # تحميل Excel
        # ==========================================

        output = BytesIO()

        edited_df.to_excel(
            output,
            index=False
        )

        output.seek(0)

        st.download_button(
            label="⬇️ تحميل Excel",
            data=output,
            file_name="approved_meds.xlsx",
            mime=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            )
        )


        # ==========================================
        # توليد PDF
        # ==========================================

        if st.button("📄 توليد إيصال PDF"):

            try:

                class PDF(FPDF):

                    def __init__(self):

                        super().__init__()

                        self.add_font(
                            "Amiri",
                            "",
                            "Amiri-Regular.ttf",
                            uni=True
                        )

                        self.add_font(
                            "Amiri",
                            "B",
                            "Amiri-Bold.ttf",
                            uni=True
                        )


                    def header(self):

                        self.set_fill_color(
                            230, 230, 230
                        )

                        if os.path.exists("logo.png"):

                            self.image(
                                "logo.png",
                                x=10,
                                y=8,
                                w=20
                            )

                        self.set_font(
                            "Amiri",
                            "B",
                            14
                        )

                        self.cell(
                            0,
                            10,
                            reshape_arabic(
                                "صيدلية د/ ماركو عاطف"
                            ),
                            ln=1,
                            align="C"
                        )

                        self.set_font(
                            "Amiri",
                            "",
                            11
                        )

                        self.cell(
                            0,
                            10,
                            reshape_arabic(
                                "م.ض: 082-411-303"
                            ),
                            ln=1,
                            align="C"
                        )

                        self.cell(
                            0,
                            10,
                            reshape_arabic(
                                "س.ت: 93274"
                            ),
                            ln=1,
                            align="C"
                        )

                        self.set_font(
                            "Amiri",
                            "",
                            10
                        )

                        self.cell(
                            0,
                            10,
                            reshape_arabic(
                                "العنوان: اسيوط - ش الجمهورية - 1 تقسيم الخياط"
                            ),
                            ln=1,
                            align="C"
                        )

                        self.ln(5)


                    def footer(self):

                        self.set_y(-20)

                        self.set_font(
                            "Amiri",
                            "",
                            10
                        )

                        self.set_text_color(100)

                        self.cell(
                            0,
                            10,
                            reshape_arabic(
                                "شكراً لتعاملكم معنا ❤"
                            ),
                            ln=1,
                            align="C"
                        )

                        self.cell(
                            0,
                            10,
                            reshape_arabic(
                                f"صفحة رقم {self.page_no()}"
                            ),
                            align="C"
                        )


                # إنشاء ملف PDF
                pdf = PDF()

                pdf.add_page()

                pdf.set_font(
                    "Amiri",
                    "",
                    11
                )


                # ==========================================
                # بيانات العميل
                # ==========================================

                # تنظيف الاسم المستخرج من الفاتورة
                client_name = str(client_name).strip()

                # تحويل الحروف العربية Presentation Forms إلى حروف عربية عادية
                

                client_name = unicodedata.normalize("NFKC", client_name)
                st.write("Raw extracted name:", repr(client_name))

                # معالجة الاسم والعبارة بشكل منفصل
                pdf.cell(0, 10,reshape_arabic("اسم العميل:"),ln=1,align="R")
                pdf.cell(0, 10,reshape_arabic(client_name),ln=1,align="R")

                pdf.cell(
                    0,
                    10,
                    reshape_arabic(
                        "التاريخ: " + dispensed_date
                    ),
                    ln=1,
                    align="R"
                )

                pdf.ln(5)


                # ==========================================
                # جدول الإيصال
                # ==========================================

                headers = [
                    "اسم الصنف",
                    "الكمية",
                    "سعر الوحدة",
                    "سعر الكمية"
                ]

                col_widths = [
                    80,
                    25,
                    30,
                    35
                ]

                row_height = 10

                row_count = 0

                rows_per_page = 25


                def draw_table_header():

                    pdf.set_fill_color(
                        230, 230, 230
                    )

                    pdf.set_font(
                        "Amiri",
                        "B",
                        12
                    )

                    for i, h in enumerate(headers):

                        pdf.cell(
                            col_widths[i],
                            row_height,
                            reshape_arabic(h),
                            border=1,
                            align="C",
                            fill=True
                        )

                    pdf.ln()


                draw_table_header()


                for index, row in edited_df.iterrows():

                    if row_count >= rows_per_page:

                        pdf.add_page()

                        draw_table_header()

                        row_count = 0


                    pdf.set_font(
                        "Amiri",
                        "",
                        11
                    )

                    pdf.cell(
                        col_widths[0],
                        row_height,
                        reshape_arabic(
                            str(row["اسم الصنف"])
                        ),
                        border=1,
                        align="C"
                    )

                    pdf.cell(
                        col_widths[1],
                        row_height,
                        str(row["الكمية"]),
                        border=1,
                        align="C"
                    )

                    pdf.cell(
                        col_widths[2],
                        row_height,
                        f'{row["سعر الوحدة"]:.2f}',
                        border=1,
                        align="C"
                    )

                    pdf.cell(
                        col_widths[3],
                        row_height,
                        f'{row["سعر الكمية"]:.2f}',
                        border=1,
                        align="C"
                    )

                    pdf.ln()

                    row_count += 1


                # ==========================================
                # الإجمالي
                # ==========================================

                pdf.ln(5)

                pdf.cell(
                    0,
                    10,
                    reshape_arabic(
                        f"عدد الأصناف: {len(edited_df)}"
                    ),
                    ln=1,
                    align="R"
                )

                pdf.cell(
                    0,
                    10,
                    reshape_arabic(
                        f"الإجمالي: {edited_df['سعر الكمية'].sum():.2f} EGP"
                    ),
                    ln=1,
                    align="R"
                )


                # ==========================================
                # تجهيز الملف للتحميل
                # ==========================================

                pdf_output = pdf.output(dest="S")

                if isinstance(pdf_output, str):

                    pdf_output = pdf_output.encode("latin-1")

                pdf_buffer = BytesIO(
                    bytes(pdf_output)
                )


                base_name = os.path.splitext(
                    uploaded_file.name
                )[0]

                output_name = (
                    f"{base_name}_receipt.pdf"
                )

                st.download_button(
                    label="⬇️ تحميل إيصال PDF",
                    data=pdf_buffer,
                    file_name=output_name,
                    mime="application/pdf"
                )


            except Exception as e:

                st.error(
                    f"حدث خطأ أثناء إنشاء الإيصال: {e}"
                )


    else:

        st.info(
            "ℹ️ لم يتم التعرف على أي أصناف حتى الآن."
        )

        with st.expander("عرض النص المستخرج من الفاتورة"):

            st.text(full_text)



