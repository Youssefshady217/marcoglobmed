import streamlit as st
import pdfplumber
import pandas as pd
from io import BytesIO
from fpdf import FPDF
import arabic_reshaper
from bidi.algorithm import get_display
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
    return get_display(arabic_reshaper.reshape(str(text)))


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
                st.success("تم تسجيل الدخول بنجاح")
                st.rerun()

            else:
                st.error("اسم المستخدم أو كلمة المرور غير صحيحة")

    st.stop()


# ==========================================
# الصفحة الرئيسية
# ==========================================

st.title("صيدلية د/ ماركو عاطف")

uploaded_file = st.file_uploader(
    "ارفع ملف PDF يحتوي على جدول",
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
    # يدعم GIG و Misr Insurance
    # ==========================================

    med_list = []

    # التعرف على بداية الصنف سواء:
    # 1- MEDICINE
    # أو PHARMACY 1- MEDICINE

    item_start_pattern = re.compile(
        r"^\s*(?:PHARMACY\s+)?(\d+)\s*-\s*(.*)$",
        re.IGNORECASE
    )

    # تحديد أماكن بداية الأصناف

    item_positions = []

    for index, line in enumerate(lines):

        item_start = item_start_pattern.match(line)

        if item_start:
            item_positions.append(index)


    # ==========================================
    # معالجة كل صنف بشكل منفصل
    # ==========================================

    for position, start_index in enumerate(item_positions):

        if position + 1 < len(item_positions):

            end_index = item_positions[position + 1]

        else:

            end_index = len(lines)

        # تجميع كل أسطر الصنف
        item_block = "\n".join(
            lines[start_index:end_index]
        )

        # استخراج رقم الصنف
        number_match = item_start_pattern.match(
            lines[start_index]
        )

        if not number_match:
            continue

        item_number = number_match.group(1)


        # ==========================================
        # استخراج اسم الدواء
        # ==========================================

        name_match = re.search(
            r"^\s*(?:PHARMACY\s+)?\d+\s*-\s*(.*?)\s*/",
            item_block,
            re.IGNORECASE | re.DOTALL
        )

        if not name_match:
            continue

        med_name = name_match.group(1).strip()

        med_name = re.sub(
            r"\s+",
            " ",
            med_name
        )


        qty = 0.0
        unit_price = 0.0


        # ==========================================
        # النوع الأول: تنسيق GIG
        #
        # EGP 87.000 Box 1 87.000 Box 1 87.000
        #
        # Unit Price = بعد EGP
        # Approved Qty = الرقم بعد Box الثانية
        # ==========================================

        gig_match = re.search(
            r"EGP\s*([\d,]+\.\d+)"
            r"\s+[A-Za-z]+\s+(\d+)"
            r"\s+[\d,]+\.\d+"
            r"\s+[A-Za-z]+\s+(\d+)"
            r"\s+[\d,]+\.\d+",
            item_block,
            re.IGNORECASE | re.DOTALL
        )

        if gig_match:

            unit_price = float(
                gig_match.group(1).replace(",", "")
            )

            qty = float(
                gig_match.group(3)
            )


        else:

            # ==========================================
            # النوع الثاني: الفواتير القديمة
            #
            # 25.000 Box 1 EGP 25.000 1 25.000
            #
            # Unit Price = الرقم قبل Box
            # Approved Qty = الرقم بعد إجمالي EGP
            # ==========================================

            old_match = re.search(
                r"([\d,]+\.\d+)"
                r"\s+[A-Za-z]+\s+(\d+)"
                r"\s+EGP\s+([\d,]+\.\d+)"
                r"\s+(\d+)\s+[\d,]+\.\d+",
                item_block,
                re.IGNORECASE | re.DOTALL
            )

            if old_match:

                unit_price = float(
                    old_match.group(1).replace(",", "")
                )

                qty = float(
                    old_match.group(4)
                )


        # ==========================================
        # إضافة الصنف بعد نجاح الاستخراج
        # ==========================================

        if qty > 0 and unit_price > 0 and med_name:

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


    # ==========================================
    # عرض النتائج
    # ==========================================

    if med_list:

        df = pd.DataFrame(med_list)

        st.success(
            f"تم التعرف على {len(med_list)} أصناف بنجاح"
        )

        st.subheader(
            "جدول الأدوية المستخرجة (قابل للتعديل):"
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

                        # تسجيل الخطوط مرة واحدة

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

                        self.set_text_color(
                            100
                        )

                        self.cell(
                            0,
                            10,
                            reshape_arabic(
                                "شكراً لتعاملكم معنا"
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


                # ==========================================
                # إنشاء ملف PDF
                # ==========================================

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

                pdf.cell(
                    0,
                    10,
                    reshape_arabic(
                        f"اسم العميل: {client_name}"
                    ),
                    ln=1,
                    align="R"
                )

                pdf.cell(
                    0,
                    10,
                    reshape_arabic(
                        f"التاريخ: {dispensed_date}"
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
            "لم يتم التعرف على أي أصناف حتى الآن."
        )

        # إظهار النص المستخرج للمساعدة في اكتشاف المشكلة

        with st.expander("عرض النص المستخرج من الفاتورة"):

            st.text(full_text)


