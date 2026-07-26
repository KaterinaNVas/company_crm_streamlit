import re
import os
from pathlib import Path
from datetime import datetime
import io

import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError


# ==================== НАСТРОЙКИ БАЗЫ ДАННЫХ ====================

APP_DIR = Path(__file__).resolve().parent
LOCAL_DATA_DIR = Path(os.getenv("APP_DATA_DIR", APP_DIR / "data"))
LOCAL_DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = LOCAL_DATA_DIR / "companies.db"


def get_database_url() -> str:
    """Берёт адрес облачной БД из окружения/секретов или включает локальный SQLite."""
    database_url = os.getenv("DATABASE_URL", "").strip()

    if not database_url:
        try:
            database_url = str(st.secrets.get("DATABASE_URL", "")).strip()
        except (FileNotFoundError, KeyError):
            database_url = ""

    # Некоторые облачные сервисы всё ещё выдают устаревший префикс.
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

    return database_url or f"sqlite:///{DB_PATH.as_posix()}"


@st.cache_resource
def get_engine():
    """Создаёт один пул подключений на всё приложение."""
    database_url = get_database_url()
    kwargs = {"pool_pre_ping": True}
    if database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(database_url, **kwargs)


def normalize_company_name(name: str) -> str:
    """Нормализует название компании для поиска и проверки дубликатов."""
    return " ".join((name or "").strip().lower().split())


def init_db():
    """Инициализирует базу данных и создаёт таблицу, если её нет."""
    id_column = (
        "INTEGER PRIMARY KEY AUTOINCREMENT"
        if get_engine().dialect.name == "sqlite"
        else "BIGSERIAL PRIMARY KEY"
    )
    with get_engine().begin() as conn:
        conn.execute(text(f"""
        CREATE TABLE IF NOT EXISTS companies (
            id {id_column},
            company_name TEXT NOT NULL,
            normalized_company_name TEXT NOT NULL UNIQUE,
            address TEXT,
            contact_person TEXT,
            contact_phone TEXT,
            manager_info TEXT,
            website TEXT,
            email TEXT,
            specialties TEXT,
            foreign_students_places TEXT,
            disabled_students_places TEXT,
            career_events_participation TEXT,
            employed_practice_count TEXT,
            extra_info TEXT,
            created_at TEXT,
            updated_at TEXT
        )
    """))


def company_exists(normalized_company_name: str, company_id: int | None = None) -> bool:
    """Проверяет, существует ли компания с таким нормализованным названием."""
    sql = "SELECT id FROM companies WHERE normalized_company_name = :name"
    params = {"name": normalized_company_name}
    if company_id is not None:
        sql += " AND id != :company_id"
        params["company_id"] = company_id
    with get_engine().connect() as conn:
        return conn.execute(text(sql), params).first() is not None


def add_company(data: dict):
    """Добавляет новую компанию в базу данных."""
    normalized_company_name = normalize_company_name(data["company_name"])

    if company_exists(normalized_company_name):
        raise ValueError("Такая организация уже есть в базе.")

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    params = {
        "company_name": data["company_name"].strip(),
        "normalized_company_name": normalized_company_name,
        **{key: data.get(key, "") for key in (
            "address", "contact_person", "contact_phone", "manager_info",
            "website", "email", "specialties", "foreign_students_places",
            "disabled_students_places", "career_events_participation",
            "employed_practice_count", "extra_info",
        )},
        "created_at": now,
        "updated_at": now,
    }
    try:
        with get_engine().begin() as conn:
            conn.execute(text("""
        INSERT INTO companies (
            company_name,
            normalized_company_name,
            address,
            contact_person,
            contact_phone,
            manager_info,
            website,
            email,
            specialties,
            foreign_students_places,
            disabled_students_places,
            career_events_participation,
            employed_practice_count,
            extra_info,
            created_at,
            updated_at
        )
        VALUES (
            :company_name, :normalized_company_name, :address, :contact_person,
            :contact_phone, :manager_info, :website, :email, :specialties,
            :foreign_students_places, :disabled_students_places,
            :career_events_participation, :employed_practice_count, :extra_info,
            :created_at, :updated_at
        )
    """), params)
    except IntegrityError as exc:
        raise ValueError("Такая организация уже есть в базе.") from exc


def update_company(company_id: int, data: dict):
    """Обновляет данные компании по её ID."""
    normalized_company_name = normalize_company_name(data["company_name"])

    if company_exists(normalized_company_name, company_id=company_id):
        raise ValueError("Организация с таким названием уже есть в базе.")

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    params = {
        "company_id": company_id,
        "company_name": data["company_name"].strip(),
        "normalized_company_name": normalized_company_name,
        **{key: data.get(key, "") for key in (
            "address", "contact_person", "contact_phone", "manager_info",
            "website", "email", "specialties", "foreign_students_places",
            "disabled_students_places", "career_events_participation",
            "employed_practice_count", "extra_info",
        )},
        "updated_at": now,
    }
    try:
        with get_engine().begin() as conn:
            conn.execute(text("""
        UPDATE companies
        SET company_name = :company_name,
            normalized_company_name = :normalized_company_name,
            address = :address,
            contact_person = :contact_person,
            contact_phone = :contact_phone,
            manager_info = :manager_info,
            website = :website,
            email = :email,
            specialties = :specialties,
            foreign_students_places = :foreign_students_places,
            disabled_students_places = :disabled_students_places,
            career_events_participation = :career_events_participation,
            employed_practice_count = :employed_practice_count,
            extra_info = :extra_info,
            updated_at = :updated_at
        WHERE id = :company_id
    """), params)
    except IntegrityError as exc:
        raise ValueError("Организация с таким названием уже есть в базе.") from exc


def delete_company(company_id: int):
    """Удаляет компанию по ID."""
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM companies WHERE id = :id"), {"id": company_id})


def clear_all_companies():
    """Удаляет все компании из базы."""
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM companies"))


def load_companies() -> pd.DataFrame:
    """Загружает все компании из базы в DataFrame с понятными названиями колонок."""
    with get_engine().connect() as conn:
        return pd.read_sql_query(
        text("""
        SELECT
            id AS "№",
            company_name AS "Название организации",
            address AS "Адрес",
            contact_person AS "ФИО контактного лица, должность",
            contact_phone AS "Телефон",
            manager_info AS "ФИО руководителя, должность",
            website AS "Ссылка на сайт",
            email AS "Почта",
            specialties AS "Для каких специальностей",
            foreign_students_places AS "Места для иностранных студентов",
            disabled_students_places AS "Места для студентов с инвалидностью, ОВЗ",
            career_events_participation AS "Участие в карьерных мероприятиях",
            employed_practice_count AS "Кол-во трудоустроенных, практика",
            extra_info AS "Дополнительная информация"
        FROM companies
        ORDER BY id
        """),
        conn,
    )


def export_to_excel(df: pd.DataFrame) -> bytes:
    """
    Экспортирует DataFrame в Excel-файл с автонастройкой ширины колонок.
    Возвращает файл в виде байтов для скачивания.
    """
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Организации')
        
        # Автоматическая настройка ширины колонок
        worksheet = writer.sheets['Организации']
        for column in worksheet.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except (TypeError, ValueError):
                    pass
            adjusted_width = min(max_length + 2, 50)
            worksheet.column_dimensions[column_letter].width = adjusted_width
    
    return output.getvalue()


# ==================== ИМПОРТ ====================

def find_first_existing_value(row, possible_columns):
    """Ищет первое непустое значение в списке возможных колонок."""
    for col in possible_columns:
        if col in row.index:
            value = row.get(col, "")
            if not pd.isna(value):
                value = str(value).strip()
                if value and value.lower() != "nan":
                    return value
    return ""


def import_dataframe(df: pd.DataFrame):
    """Импортирует данные из DataFrame в базу."""
    imported = 0
    skipped = 0
    skipped_names = []

    for _, row in df.iterrows():
        company_name = find_first_existing_value(row, [
            "Название организации",
            "Название предприятия",
            "Организация",
            "Предприятие",
            "Компания",
            "Наименование организации",
            "Наименование предприятия",
        ])

        if not company_name:
            skipped += 1
            skipped_names.append("строка без названия организации")
            continue

        data = {
            "company_name": company_name,
            "address": find_first_existing_value(row, [
                "Адрес",
                "Адрес организации",
                "Адрес предприятия",
                "Юридический адрес",
                "Фактический адрес",
            ]),
            "contact_person": find_first_existing_value(row, [
                "ФИО контактного лица, должность",
                "ФИО, контактного лица, должность",
                "Контактное лицо",
                "ФИО контактного лица",
            ]),
            "contact_phone": find_first_existing_value(row, [
                "Телефон",
                "Контактный телефон",
                "Номер телефона",
            ]),
            "manager_info": find_first_existing_value(row, [
                "ФИО руководителя, должность",
                "Руководитель",
                "ФИО руководителя",
            ]),
            "website": find_first_existing_value(row, [
                "Ссылка на сайт",
                "Сайт",
                "Website",
            ]),
            "email": find_first_existing_value(row, [
                "Почта",
                "Email",
                "E-mail",
                "Электронная почта",
            ]),
            "specialties": find_first_existing_value(row, [
                "Для каких специальностей",
                "Специальность",
                "Специальности",
            ]),
            "foreign_students_places": find_first_existing_value(row, [
                "Места для иностранных студентов",
                "Места для иностранцев",
                "Иностранные студенты",
            ]),
            "disabled_students_places": find_first_existing_value(row, [
                "Места для студентов с инвалидностью, ОВЗ",
                "Места для студентов с инвалидностью",
                "ОВЗ",
            ]),
            "career_events_participation": find_first_existing_value(row, [
                "Участие в карьерных мероприятиях",
                "Карьерные мероприятия",
            ]),
            "employed_practice_count": find_first_existing_value(row, [
                "Кол-во трудоустроенных, практика",
                "Количество трудоустроенных, практика",
                "Трудоустроенные",
                "Практика",
            ]),
            "extra_info": find_first_existing_value(row, [
                "Дополнительная информация",
                "Доп. инфа",
                "Дополнительная инфа",
                "Комментарий",
                "Комментарии",
            ]),
        }

        try:
            add_company(data)
            imported += 1
        except ValueError:
            skipped += 1
            skipped_names.append(company_name)

    return imported, skipped, skipped_names


def google_sheet_to_csv_url(url: str) -> str:
    """Преобразует URL Google Sheets в ссылку для скачивания CSV."""
    sheet_id_match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", url)
    gid_match = re.search(r"gid=([0-9]+)", url)

    if not sheet_id_match:
        raise ValueError("Не удалось найти ID Google-таблицы в ссылке.")

    sheet_id = sheet_id_match.group(1)
    gid = gid_match.group(1) if gid_match else "0"

    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"


def import_excel(uploaded_file):
    """Импортирует данные из загруженного Excel-файла."""
    df = pd.read_excel(uploaded_file)
    return import_dataframe(df)


def import_google_sheet(sheet_url: str):
    """Импортирует данные из Google Sheets по ссылке."""
    csv_url = google_sheet_to_csv_url(sheet_url)
    df = pd.read_csv(csv_url)
    return import_dataframe(df)


# ==================== UI ФОРМЫ ====================

def company_form(defaults=None):
    """Создаёт форму для добавления/редактирования компании."""
    defaults = defaults or {}

    with st.form("company_form"):
        company_name = st.text_input(
            "Название организации *",
            value=defaults.get("company_name", ""),
        )

        address = st.text_input(
            "Адрес",
            value=defaults.get("address", ""),
        )

        contact_person = st.text_area(
            "ФИО контактного лица, должность",
            value=defaults.get("contact_person", ""),
            height=80,
        )

        contact_phone = st.text_input(
            "Телефон",
            value=defaults.get("contact_phone", ""),
        )

        manager_info = st.text_area(
            "ФИО руководителя, должность",
            value=defaults.get("manager_info", ""),
            height=80,
        )

        website = st.text_input(
            "Ссылка на сайт",
            value=defaults.get("website", ""),
        )

        email = st.text_input(
            "Почта",
            value=defaults.get("email", ""),
        )

        specialties = st.text_area(
            "Для каких специальностей",
            value=defaults.get("specialties", ""),
            height=100,
        )

        foreign_students_places = st.text_area(
            "Места для иностранных студентов",
            value=defaults.get("foreign_students_places", ""),
            height=90,
        )

        disabled_students_places = st.text_area(
            "Места для студентов с инвалидностью, ОВЗ",
            value=defaults.get("disabled_students_places", ""),
            height=90,
        )

        career_events_participation = st.text_area(
            "Участие в карьерных мероприятиях",
            value=defaults.get("career_events_participation", ""),
            height=90,
        )

        employed_practice_count = st.text_input(
            "Кол-во трудоустроенных, практика",
            value=defaults.get("employed_practice_count", ""),
        )

        extra_info = st.text_area(
            "Дополнительная информация",
            value=defaults.get("extra_info", ""),
            height=100,
        )

        submitted = st.form_submit_button("Сохранить")

    if not submitted:
        return None

    if not company_name.strip():
        st.error("Введите название организации.")
        return None

    return {
        "company_name": company_name,
        "address": address,
        "contact_person": contact_person,
        "contact_phone": contact_phone,
        "manager_info": manager_info,
        "website": website,
        "email": email,
        "specialties": specialties,
        "foreign_students_places": foreign_students_places,
        "disabled_students_places": disabled_students_places,
        "career_events_participation": career_events_participation,
        "employed_practice_count": employed_practice_count,
        "extra_info": extra_info,
    }


# ==================== ОСНОВНАЯ ФУНКЦИЯ ====================

def main():
    st.set_page_config(
        page_title="База организаций",
        page_icon="🏢",
        layout="wide",
    )

    init_db()

    st.title("🏢 База организаций")
    st.caption("База для хранения организаций, адресов, контактных лиц, мест практики и карьерных мероприятий.")

    page = st.sidebar.radio(
        "Меню",
        [
            "Список организаций",
            "Добавить организацию",
            "Редактировать",
            "Импорт / экспорт",
        ],
    )

    df = load_companies()

    if page == "Список организаций":
        st.subheader("Список организаций")

        col1, col2 = st.columns(2)

        with col1:
            search = st.text_input("Общий поиск")

        with col2:
            specialty_search = st.text_input("Поиск только по специальности")

        filtered = df.copy()

        if search:
            search_lower = search.lower()
            mask = filtered.astype(str).apply(
                lambda row: row.str.lower().str.contains(
                    search_lower, na=False, regex=False
                ).any(),
                axis=1,
            )
            filtered = filtered[mask]

        if specialty_search:
            specialty_search_lower = specialty_search.lower()
            filtered = filtered[
                filtered["Для каких специальностей"]
                .astype(str)
                .str.lower()
                .str.contains(specialty_search_lower, na=False, regex=False)
            ]

        st.write(f"Найдено записей: **{len(filtered)}**")
        st.dataframe(filtered, use_container_width=True, hide_index=True)

    elif page == "Добавить организацию":
        st.subheader("Добавить организацию")

        data = company_form()

        if data:
            try:
                add_company(data)
                st.success("Организация добавлена.")
                st.rerun()
            except ValueError as e:
                st.error(str(e))

    elif page == "Редактировать":
        st.subheader("Редактировать или удалить организацию")

        if df.empty:
            st.info("Пока нет организаций.")
            return

        company_options = {
            f"{row['Название организации']} — № {row['№']}": row["№"]
            for _, row in df.iterrows()
        }

        selected_label = st.selectbox("Выберите организацию", list(company_options.keys()))
        selected_id = company_options[selected_label]

        with get_engine().connect() as conn:
            row = pd.read_sql_query(
                text("SELECT * FROM companies WHERE id = :id"),
                conn,
                params={"id": selected_id},
            ).iloc[0].to_dict()

        defaults = {
            "company_name": row.get("company_name", ""),
            "address": row.get("address", ""),
            "contact_person": row.get("contact_person", ""),
            "contact_phone": row.get("contact_phone", ""),
            "manager_info": row.get("manager_info", ""),
            "website": row.get("website", ""),
            "email": row.get("email", ""),
            "specialties": row.get("specialties", ""),
            "foreign_students_places": row.get("foreign_students_places", ""),
            "disabled_students_places": row.get("disabled_students_places", ""),
            "career_events_participation": row.get("career_events_participation", ""),
            "employed_practice_count": row.get("employed_practice_count", ""),
            "extra_info": row.get("extra_info", ""),
        }

        data = company_form(defaults)

        if data:
            try:
                update_company(selected_id, data)
                st.success("Изменения сохранены.")
                st.rerun()
            except ValueError as e:
                st.error(str(e))

        st.divider()

        confirm_delete = st.checkbox("Подтверждаю удаление выбранной организации")
        if st.button(
            "Удалить организацию",
            type="secondary",
            disabled=not confirm_delete,
        ):
            delete_company(selected_id)
            st.warning("Организация удалена.")
            st.rerun()

    elif page == "Импорт / экспорт":
        st.subheader("Импорт из Google Sheets")

        st.info(
            "В Google Sheets должен быть открыт доступ по ссылке: "
            "Файл → Поделиться → Общий доступ → Все, у кого есть ссылка → Читатель."
        )

        sheet_url = st.text_input(
            "Ссылка на Google-таблицу",
            placeholder="https://docs.google.com/spreadsheets/d/...",
        )

        if st.button("Импортировать из Google Sheets"):
            if not sheet_url.strip():
                st.error("Вставьте ссылку на Google-таблицу.")
            else:
                try:
                    imported, skipped, skipped_names = import_google_sheet(sheet_url.strip())
                    st.success(f"Добавлено: {imported}. Пропущено дублей/пустых строк: {skipped}.")
                    if skipped_names:
                        with st.expander("Что было пропущено"):
                            st.write(skipped_names[:200])
                    st.rerun()
                except Exception as e:
                    st.error(f"Не получилось импортировать таблицу: {e}")

        st.divider()
        st.subheader("Импорт из Excel")

        uploaded_file = st.file_uploader(
            "Загрузите Excel-файл",
            type=["xlsx", "xls"],
        )

        if uploaded_file:
            if st.button("Импортировать Excel"):
                try:
                    imported, skipped, skipped_names = import_excel(uploaded_file)
                    st.success(f"Добавлено: {imported}. Пропущено дублей/пустых строк: {skipped}.")
                    if skipped_names:
                        with st.expander("Что было пропущено"):
                            st.write(skipped_names[:200])
                    st.rerun()
                except Exception as e:
                    st.error(f"Не получилось импортировать Excel: {e}")

        st.divider()
        st.subheader("Очистить базу")

        st.warning("Это действие удалит все организации из базы. Отменить его нельзя.")

        confirm_clear = st.checkbox("Я понимаю, что все данные будут удалены")

        if st.button("Очистить всю базу", type="secondary", disabled=not confirm_clear):
            clear_all_companies()
            st.success("База полностью очищена.")
            st.rerun()

        st.divider()
        st.subheader("Экспорт")

        export_df = load_companies()

        if export_df.empty:
            st.info("Нет данных для экспорта.")
        else:
            col1, col2 = st.columns(2)

            with col1:
                # Экспорт в CSV
                csv = export_df.to_csv(index=False).encode("utf-8-sig")
                st.download_button(
                    "📄 Скачать CSV",
                    data=csv,
                    file_name=f"organizations_export_{datetime.now().strftime('%Y-%m-%d')}.csv",
                    mime="text/csv",
                    use_container_width=True,
                )

            with col2:
                # Экспорт в Excel
                excel_data = export_to_excel(export_df)
                st.download_button(
                    "📊 Скачать Excel",
                    data=excel_data,
                    file_name=f"organizations_export_{datetime.now().strftime('%Y-%m-%d')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                )

            st.caption(f"Всего записей для экспорта: **{len(export_df)}**")


if __name__ == "__main__":
    main()