# app.py
import streamlit as st
import pandas as pd
import io
import os
import logging
from google import genai
from google.genai.errors import APIError

# --- Logging cơ bản ---
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# --- Cấu hình Trang Streamlit ---
st.set_page_config(
    page_title="App Thẩm định Phương án Kinh doanh",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.title("🧾 Ứng dụng Thẩm định Phương án Kinh doanh (Streamlit)")
st.caption("Upload báo cáo tài chính đơn giản (Chỉ tiêu | Năm trước | Năm sau) → Tính tăng trưởng, tỷ trọng, chỉ số cơ bản → Nhận xét AI (Gemini).")

# --- Utils ---
def safe_to_numeric(series):
    """Chuyển chuỗi sang số, thay NaN bằng 0"""
    return pd.to_numeric(series, errors='coerce').fillna(0)

@st.cache_data(show_spinner=False)
def process_financial_data(df: pd.DataFrame) -> pd.DataFrame:
    """
    Tính tốc độ tăng trưởng và tỷ trọng cơ cấu tài sản.
    Yêu cầu df có 3 cột: 'Chỉ tiêu', 'Năm trước', 'Năm sau'
    """
    df = df.copy()
    # Chuẩn hóa tên cột
    df.columns = [c.strip() for c in df.columns[:3]]
    df = df.rename(columns={df.columns[0]: 'Chỉ tiêu', df.columns[1]: 'Năm trước', df.columns[2]: 'Năm sau'})

    # Convert số
    df['Năm trước'] = safe_to_numeric(df['Năm trước'])
    df['Năm sau'] = safe_to_numeric(df['Năm sau'])

    # Tốc độ tăng trưởng (xử lý chia cho 0 cẩn thận)
    df['Tốc độ tăng trưởng (%)'] = (df['Năm sau'] - df['Năm trước']) / df['Năm trước'].replace({0: 1e-9}) * 100

    # Tìm "TỔNG CỘNG TÀI SẢN" (case-insensitive)
    mask_total = df['Chỉ tiêu'].str.contains('TỔNG CỘNG TÀI SẢN', case=False, na=False)
    if not mask_total.any():
        # cho phép tên rút gọn: "TỔNG TÀI SẢN" hoặc "TỔNG CỘNG"
        mask_total = df['Chỉ tiêu'].str.contains('TỔNG T.*TÀI SẢN|TỔNG TÀI SẢN', case=False, na=False)
    if not mask_total.any():
        raise ValueError("Không tìm thấy chỉ tiêu 'TỔNG CỘNG TÀI SẢN' trong file. Vui lòng kiểm tra tên chỉ tiêu (ví dụ: 'TỔNG CỘNG TÀI SẢN').")

    total_row = df[mask_total].iloc[0]
    total_prev = float(total_row['Năm trước'])
    total_curr = float(total_row['Năm sau'])

    divisor_prev = total_prev if total_prev != 0 else 1e-9
    divisor_curr = total_curr if total_curr != 0 else 1e-9

    df['Tỷ trọng Năm trước (%)'] = df['Năm trước'] / divisor_prev * 100
    df['Tỷ trọng Năm sau (%)'] = df['Năm sau'] / divisor_curr * 100

    # Truncate / round cho hiển thị
    df['Tốc độ tăng trưởng (%)'] = df['Tốc độ tăng trưởng (%)'].round(2)
    df['Tỷ trọng Năm trước (%)'] = df['Tỷ trọng Năm trước (%)'].round(2)
    df['Tỷ trọng Năm sau (%)'] = df['Tỷ trọng Năm sau (%)'].round(2)

    return df

# --- Gọi AI (Gemini) ---
def get_ai_analysis(data_for_ai: str, api_key: str) -> str:
    """Gọi Google Gemini qua google-genai client."""
    try:
        client = genai.Client(api_key=api_key)
        model_name = 'gemini-2.5-flash'  # cập nhật theo doc nếu cần

        prompt = f"""
Bạn là một chuyên gia phân tích tài chính chuyên nghiệp. Dựa trên các chỉ số tài chính sau, hãy đưa ra nhận xét khách quan, ngắn gọn (3-4 đoạn), tập trung vào:
- Tốc độ tăng trưởng (xu hướng, mức độ bền vững)
- Thay đổi cơ cấu tài sản (dáng đi, rủi ro cô đặc)
- Khả năng thanh toán hiện hành và phát hiện các cảnh báo rủi ro

Dữ liệu:
{data_for_ai}
"""
        response = client.models.generate_content(
            model=model_name,
            contents=prompt
        )
        # response có thể là object; client lib thường có .text
        return getattr(response, "text", str(response))
    except APIError as e:
        logger.exception("Gemini APIError")
        return f"[Lỗi Gemini API] Kiểm tra khóa API / giới hạn: {e}"
    except Exception as e:
        logger.exception("Lỗi khi gọi Gemini")
        return f"[Lỗi] Không thể gọi Gemini: {e}"

# --- Sidebar: hướng dẫn & mẫu ---
with st.sidebar:
    st.header("Hướng dẫn nhanh")
    st.markdown("""
- File Excel yêu cầu 3 cột: **Chỉ tiêu | Năm trước | Năm sau** (không phân biệt thứ tự cột nếu tên đúng).
- Bắt buộc có chỉ tiêu **TỔNG CỘNG TÀI SẢN** để tính tỷ trọng.
- Sử dụng nút **Yêu cầu AI Phân tích** để gửi tóm tắt cho Gemini (cần cấu hình `GEMINI_API_KEY`).
""")
    st.download_button(
        "Tải mẫu Excel (mẫu đơn giản)",
        data=(
            pd.DataFrame({
                "Chỉ tiêu":["TỔNG CỘNG TÀI SẢN","TÀI SẢN NGẮN HẠN","NỢ NGẮN HẠN","TÀI SẢN DÀI HẠN"],
                "Năm trước":[1000000,400000,500000,500000],
                "Năm sau":[1200000,450000,400000,750000]
            }).to_excel(index=False, engine='openpyxl')
        ),
        file_name="mau_bao_cao_tai_chinh.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    st.markdown("---")
    st.markdown("Cấu hình API (Streamlit Secrets): `GEMINI_API_KEY`")

# --- Tải file ---
uploaded_file = st.file_uploader(
    "1. Tải file Excel Báo cáo Tài chính (Chỉ tiêu | Năm trước | Năm sau)",
    type=['xlsx', 'xls', 'csv']
)

if uploaded_file is None:
    st.info("Vui lòng tải lên file Excel/CSV để bắt đầu phân tích.")
    st.stop()

# --- Đọc file ---
try:
    if uploaded_file.name.lower().endswith('.csv'):
        df_raw = pd.read_csv(uploaded_file)
    else:
        df_raw = pd.read_excel(uploaded_file)
except Exception as e:
    st.error(f"Lỗi khi đọc file: {e}")
    st.stop()

# Kiểm tra tối thiểu
if df_raw.shape[1] < 3:
    st.error("File phải chứa tối thiểu 3 cột: 'Chỉ tiêu', 'Năm trước', 'Năm sau'.")
    st.stop()

# Ánh xạ tên cột phổ biến
possible_cols = [c.strip().upper() for c in df_raw.columns.tolist()]
# Nếu cột đã có tên đúng thì giữ, nếu không cố gắng rename theo thứ tự
# (bảo toàn dữ liệu gốc)
try:
    df_processed = process_financial_data(df_raw.iloc[:, :3])
except Exception as e:
    st.error(f"Lỗi xử lý dữ liệu: {e}")
    st.stop()

# --- Hiển thị kết quả chính ---
st.subheader("2. Tốc độ Tăng trưởng & 3. Tỷ trọng Cơ cấu Tài sản")
st.dataframe(
    df_processed.style.format({
        'Năm trước': '{:,.0f}',
        'Năm sau': '{:,.0f}',
        'Tốc độ tăng trưởng (%)': '{:.2f}%',
        'Tỷ trọng Năm trước (%)': '{:.2f}%',
        'Tỷ trọng Năm sau (%)': '{:.2f}%'
    }),
    use_container_width=True
)

# --- Tính các chỉ số tài chính cơ bản ---
st.subheader("4. Các Chỉ số Tài chính Cơ bản")
def get_first_value_contains(df, pattern):
    try:
        return df[df['Chỉ tiêu'].str.contains(pattern, case=False, na=False)]['Năm sau'].iloc[0]
    except Exception:
        return None

tsnh_n = get_first_value_contains(df_processed, 'TÀI SẢN NGẮN HẠN')
tsnh_n_1 = df_processed[df_processed['Chỉ tiêu'].str.contains('TÀI SẢN NGẮN HẠN', case=False, na=False)]['Năm trước'].iloc[0] if tsnh_n is not None else None
no_nh_n = get_first_value_contains(df_processed, 'NỢ NGẮN HẠN')
no_nh_n_1 = df_processed[df_processed['Chỉ tiêu'].str.contains('NỢ NGẮN HẠN', case=False, na=False)]['Năm trước'].iloc[0] if no_nh_n is not None else None

metrics = {}
if tsnh_n is not None and no_nh_n is not None:
    try:
        curr_ratio_n = float(tsnh_n) / (float(no_nh_n) if float(no_nh_n) != 0 else 1e-9)
        curr_ratio_n_1 = float(tsnh_n_1) / (float(no_nh_n_1) if float(no_nh_n_1) != 0 else 1e-9)
        metrics['Thanh toán hiện hành (N-1)'] = round(curr_ratio_n_1, 2)
        metrics['Thanh toán hiện hành (N)'] = round(curr_ratio_n, 2)
    except Exception:
        pass

col1, col2 = st.columns(2)
with col1:
    if 'Thanh toán hiện hành (N-1)' in metrics:
        st.metric("Thanh toán hiện hành (N-1)", f"{metrics['Thanh toán hiện hành (N-1)']:.2f} lần")
    else:
        st.write("Thiếu dữ liệu để tính 'Thanh toán hiện hành (N-1)'.")
with col2:
    if 'Thanh toán hiện hành (N)' in metrics:
        delta = metrics['Thanh toán hiện hành (N)'] - metrics.get('Thanh toán hiện hành (N-1)', 0)
        st.metric("Thanh toán hiện hành (N)", f"{metrics['Thanh toán hiện hành (N)']:.2f} lần", delta=f"{delta:.2f}")
    else:
        st.write("Thiếu dữ liệu để tính 'Thanh toán hiện hành (N)'.")

# --- Xuất file kết quả ---
buf = io.BytesIO()
with pd.ExcelWriter(buf, engine='openpyxl') as writer:
    df_processed.to_excel(writer, index=False, sheet_name='KQ')
buf.seek(0)
st.download_button("Tải kết quả phân tích (Excel)", data=buf, file_name="ket_qua_phan_tich.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# --- Chuẩn bị dữ liệu tóm tắt gửi cho AI ---
st.subheader("5. Nhận xét Tình hình Tài chính (AI)")

data_for_ai = f"""
Bảng phân tích (đã tính tốc độ tăng trưởng và tỷ trọng):\n{df_processed.to_markdown(index=False)}

Các chỉ số rút gọn:
- Thanh toán hiện hành (N-1): {metrics.get('Thanh toán hiện hành (N-1)', 'N/A')}
- Thanh toán hiện hành (N): {metrics.get('Thanh toán hiện hành (N)', 'N/A')}
"""

# Nút gọi AI
if st.button("Yêu cầu AI Phân tích"):
    api_key = st.secrets.get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not api_key:
        st.error("Không tìm thấy GEMINI_API_KEY. Vui lòng cấu hình secrets (Streamlit Cloud) hoặc biến môi trường.")
    else:
        with st.spinner("Đang gửi dữ liệu đến Gemini..."):
            ai_result = get_ai_analysis(data_for_ai, api_key)
            st.markdown("**Kết quả Phân tích từ Gemini AI:**")
            st.info(ai_result)

# --- Trợ giúp debug: hiển thị dataframe thô ẩn nếu cần ---
with st.expander("Xem dữ liệu thô (Raw)"):
    st.dataframe(df_raw.head(50), use_container_width=True)

# --- Footer ---
st.markdown("---")
st.caption("Ứng dụng mẫu cho cuộc thi Chuyển đổi số Agribank — Phiên bản cho demo. Tăng cường bảo mật khi triển khai (khóa API, logging, rate limit).")
