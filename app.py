import streamlit as st
import base64
import os
from datetime import datetime
from db_cloud import get_conn, init_db
from pdf_web import generar_pdf_bytes

st.set_page_config(page_title="Facturacion ANSIRE", page_icon="logo.png", layout="wide")

# Inyectar icono real para iPhone (Apple Touch Icon)
if os.path.exists("logo.png"):
    with open("logo.png", "rb") as f:
        logo_b64 = base64.b64encode(f.read()).decode()
    st.markdown(
        f"""
        <link rel="apple-touch-icon" href="data:image/png;base64,{logo_b64}">
        <link rel="icon" type="image/png" href="data:image/png;base64,{logo_b64}">
        """,
        unsafe_allow_html=True,
    )

VIAS = ["Fontaneria", "Gas", "Electricidad", "Mantenimientos Generales"]

# --- CONTROL DE ACCESO CON CONTRASENA ---
if "autenticado" not in st.session_state:
    st.session_state.autenticado = False

if not st.session_state.autenticado:
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.title("Acceso Privado - ANSIRE")
        pwd = st.text_input("Introduce tu contrasena de acceso:", type="password")
        if st.button("Entrar", use_container_width=True):
            if pwd == st.secrets["APP_PASSWORD"]:
                st.session_state.autenticado = True
                st.rerun()
            else:
                st.error("Contrasena incorrecta.")
    st.stop()

# Inicializar tablas en la nube una vez por sesion
if "db_lista" not in st.session_state:
    init_db()
    st.session_state.db_lista = True

if "lineas_web" not in st.session_state:
    st.session_state.lineas_web = []

st.title("Sistema de Facturacion - ANSIRE")

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "1. Crear Documento", "2. Historial y PDFs", "3. Catalogo Vias", "4. Clientes", "5. Mis Datos"
])

# ================= TAB 1: CREAR DOCUMENTO =================
with tab1:
    c1, c2, c3 = st.columns(3)
    tipo = c1.selectbox("Tipo de documento", ["Factura", "Presupuesto", "Recibo Parcial", "Recibo Total"])
    prefs = {"Factura": "FAC", "Presupuesto": "PRES", "Recibo Parcial": "REC", "Recibo Total": "REC"}
    pref = prefs[tipo]
    anio = datetime.now().year

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM documentos WHERE numero LIKE %s", (f"{pref}-{anio}-%",))
    cnt = cur.fetchone()[0]
    num_auto = f"{pref}-{anio}-{cnt + 1:03d}"

    numero = c2.text_input("Numero", value=num_auto)
    fecha = c3.text_input("Fecha", value=datetime.now().strftime("%d/%m/%Y"))

    cur.execute("SELECT id, codigo, nombre, nif, direccion FROM clientes ORDER BY nombre")
    clientes = cur.fetchall()
    cli_map = {f"{r[1]} - {r[2]} ({r[3]})": r for r in clientes}

    col_cli, col_iva = st.columns([3, 1])
    sel_cli = col_cli.selectbox("Cliente", list(cli_map.keys()) if cli_map else ["Sin clientes"])
    iva_def = 0.0 if tipo in ("Recibo Parcial", "Recibo Total") else 21.0
    iva_pct = col_iva.number_input("IVA (%)", value=iva_def, step=1.0)

    doc_origen_id = None
    if tipo in ("Recibo Parcial", "Recibo Total") and sel_cli in cli_map:
        cid = cli_map[sel_cli][0]
        cur.execute("SELECT id, tipo, numero, total FROM documentos WHERE cliente_id=%s AND tipo IN ('Factura', 'Presupuesto') ORDER BY id DESC", (cid,))
        docs_orig = cur.fetchall()
        orig_map = {}
        for did, dtipo, dnum, dtot in docs_orig:
            cur.execute("SELECT COALESCE(SUM(total), 0) FROM documentos WHERE doc_origen_id=%s", (did,))
            pag = cur.fetchone()[0]
            pend = max(0.0, round(dtot - pag, 2))
            orig_map[f"{dnum} ({dtipo}) - Total: {dtot:.2f} EUR | Pendiente: {pend:.2f} EUR"] = (did, dnum, pend)
        sel_orig = st.selectbox("Vincular a Factura / Presupuesto", list(orig_map.keys()) if orig_map else ["Sin documentos"])
        if sel_orig in orig_map:
            doc_origen_id, num_o, pend_o = orig_map[sel_orig]
            if tipo == "Recibo Total" and pend_o > 0:
                if st.button(f"Cargar liquidacion total ({pend_o:.2f} EUR)"):
                    st.session_state.lineas_web = [(f"Liquidacion total pendiente de {num_o}", 1.0, pend_o, pend_o)]
                    st.rerun()
    conn.close()

    st.divider()
    st.subheader("Anadir Conceptos")
    modo_c1, modo_c2 = st.columns(2)
    with modo_c1:
        st.markdown("**1. Desde Catalogo**")
        via_sel = st.selectbox("Catalogo / Via", VIAS, key="via_doc")
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT codigo, descripcion, precio FROM catalogo WHERE categoria=%s ORDER BY codigo", (via_sel,))
        cat_rows = cur.fetchall()
        conn.close()
        cat_map = {f"[{r[0]}] {r[1]} ({r[2]:.2f} EUR)": (r[1], r[2]) for r in cat_rows}
        sel_cat = st.selectbox("Concepto", list(cat_map.keys()) if cat_map else ["Vacio"])
        cc1, cc2 = st.columns(2)
        cant_cat = cc1.number_input("Cantidad", value=1.0, min_value=0.1, step=1.0, key="cant_cat")
        prec_def = cat_map[sel_cat][1] if sel_cat in cat_map else 0.0
        prec_cat = cc2.number_input("Precio Ud (EUR)", value=float(prec_def), step=1.0, key="prec_cat")
        if st.button("+ Anadir del Catalogo", use_container_width=True) and sel_cat in cat_map:
            desc_c = cat_map[sel_cat][0]
            imp_c = round(cant_cat * prec_cat, 2)
            st.session_state.lineas_web.append((desc_c, cant_cat, prec_cat, imp_c))
            st.rerun()

    with modo_c2:
        st.markdown("**2. Concepto Libre**")
        desc_lib = st.text_input("Descripcion libre")
        cl1, cl2 = st.columns(2)
        cant_lib = cl1.number_input("Cantidad", value=1.0, min_value=0.1, step=1.0, key="cant_lib")
        prec_lib = cl2.number_input("Precio Ud (EUR)", value=0.0, step=1.0, key="prec_lib")
        if st.button("+ Anadir Concepto Libre", use_container_width=True) and desc_lib.strip():
            imp_l = round(cant_lib * prec_lib, 2)
            st.session_state.lineas_web.append((desc_lib.strip(), cant_lib, prec_lib, imp_l))
            st.rerun()

    if st.session_state.lineas_web:
        st.table([{"Descripcion": x[0], "Cant": x[1], "Precio": f"{x[2]:.2f}", "Importe": f"{x[3]:.2f}"} for x in st.session_state.lineas_web])
        if st.button("Vaciar lineas"):
            st.session_state.lineas_web = []
            st.rerun()

    notas = st.text_input("Observaciones / Detalle")
    sub = round(sum(x[3] for x in st.session_state.lineas_web), 2)
    iva_imp = round(sub * (iva_pct / 100), 2)
    total = round(sub + iva_imp, 2)
    st.markdown(f"### TOTAL: {total:.2f} EUR  *(Base: {sub:.2f} + IVA: {iva_imp:.2f})*")

    if st.button("GUARDAR Y GENERAR PDF", type="primary", use_container_width=True):
        if sel_cli not in cli_map or not st.session_state.lineas_web:
            st.warning("Selecciona un cliente y anade al menos una linea.")
        else:
            conn = get_conn()
            cur = conn.cursor()
            try:
                cur.execute("""INSERT INTO documentos (tipo, numero, fecha, cliente_id, subtotal, iva_pct, iva_imp, total, notas, doc_origen_id)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                            (tipo, numero.strip(), fecha.strip(), cli_map[sel_cli][0], sub, iva_pct, iva_imp, total, notas.strip(), doc_origen_id))
                new_id = cur.fetchone()[0]
                for d, ca, pr, im in st.session_state.lineas_web:
                    cur.execute("INSERT INTO lineas (doc_id, descripcion, cantidad, precio, importe) VALUES (%s, %s, %s, %s, %s)", (new_id, d, ca, pr, im))
                conn.commit()
                st.session_state.lineas_web = []
                pdf_bytes, pdf_name = generar_pdf_bytes(new_id)
                st.success(f"Documento {numero} guardado correctamente.")
                st.download_button("DESCARGAR PDF AHORA", data=pdf_bytes, file_name=pdf_name, mime="application/pdf", use_container_width=True)
            except Exception as e:
                conn.rollback()
                st.error(f"Error al guardar (puede que el numero ya exista): {e}")
            finally:
                conn.close()

# ================= TAB 2: HISTORIAL Y PDFS =================
with tab2:
    fb1, fb2, fb3 = st.columns([2, 1, 1])
    busq = fb1.text_input("Buscar por cliente o numero").strip().lower()
    f_tipo = fb2.selectbox("Filtrar Tipo", ["Todos", "Factura", "Presupuesto", "Recibo Parcial", "Recibo Total"])
    f_est = fb3.selectbox("Filtrar Estado", ["Todos", "Pendiente", "Parcial", "PAGADO", "Facturado", "Abonado"])

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""SELECT d.id, d.tipo, d.numero, d.fecha, c.nombre, d.subtotal, d.iva_imp, d.total, c.codigo
                   FROM documentos d JOIN clientes c ON d.cliente_id = c.id ORDER BY d.id DESC""")
    docs_all = cur.fetchall()

    docs_filtrados = {}
    tabla_hist = []
    for r in docs_all:
        estado = "-"
        if r[1] in ("Recibo Parcial", "Recibo Total"):
            estado = "Abonado"
        elif r[1] == "Presupuesto":
            cur.execute("SELECT COUNT(*) FROM documentos WHERE tipo='Factura' AND notas LIKE %s", (f"%{r[2]}%",))
            if cur.fetchone()[0] > 0:
                estado = "Facturado"
            else:
                cur.execute("SELECT COALESCE(SUM(total), 0) FROM documentos WHERE doc_origen_id=%s", (r[0],))
                pag = cur.fetchone()[0]
                pend = round(r[7] - pag, 2)
                estado = "PAGADO" if (pend <= 0 and r[7] > 0) else (f"Parcial (Falta {pend:.2f})" if pag > 0 else "Pendiente")
        elif r[1] == "Factura":
            cur.execute("SELECT COALESCE(SUM(total), 0) FROM documentos WHERE doc_origen_id=%s", (r[0],))
            pag = cur.fetchone()[0]
            pend = round(r[7] - pag, 2)
            estado = "PAGADO" if (pend <= 0 and r[7] > 0) else (f"Parcial (Falta {pend:.2f})" if pag > 0 else "Pendiente")

        if f_tipo != "Todos" and r[1] != f_tipo: continue
        if f_est != "Todos" and not estado.startswith(f_est): continue
        if busq and (busq not in r[4].lower() and busq not in r[2].lower() and busq not in r[8].lower()): continue

        etq = f"{r[2]} | {r[1]} | {r[4]} | {r[7]:.2f} EUR [{estado}]"
        docs_filtrados[etq] = r
        tabla_hist.append({"Numero": r[2], "Tipo": r[1], "Fecha": r[3], "Cliente": r[4], "Total": f"{r[7]:.2f} EUR", "Estado": estado})
    conn.close()

    if tabla_hist:
        st.dataframe(tabla_hist, use_container_width=True, hide_index=True)
        sel_doc = st.selectbox("Seleccionar documento para operar", list(docs_filtrados.keys()))
        doc_sel_row = docs_filtrados[sel_doc]

        bh1, bh2, bh3 = st.columns(3)
        with bh1:
            pdf_b, pdf_n = generar_pdf_bytes(doc_sel_row[0])
            st.download_button("Descargar PDF", data=pdf_b, file_name=pdf_n, mime="application/pdf", use_container_width=True)
        with bh2:
            if doc_sel_row[1] == "Presupuesto":
                if st.button("Convertir en Factura", use_container_width=True):
                    conn = get_conn()
                    cur = conn.cursor()
                    anio_c = datetime.now().year
                    cur.execute("SELECT COUNT(*) FROM documentos WHERE numero LIKE %s", (f"FAC-{anio_c}-%",))
                    n_num = f"FAC-{anio_c}-{cur.fetchone()[0] + 1:03d}"
                    f_hoy = datetime.now().strftime("%d/%m/%Y")
                    cur.execute("SELECT cliente_id, subtotal, iva_pct, iva_imp, total, notas FROM documentos WHERE id=%s", (doc_sel_row[0],))
                    orig = cur.fetchone()
                    n_final = f"{orig[5]} | Factura correspondiente al presupuesto {doc_sel_row[2]}.".strip(" |")
                    cur.execute("""INSERT INTO documentos (tipo, numero, fecha, cliente_id, subtotal, iva_pct, iva_imp, total, notas)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                                ("Factura", n_num, f_hoy, orig[0], orig[1], orig[2], orig[3], orig[4], n_final))
                    nid = cur.fetchone()[0]
                    cur.execute("SELECT descripcion, cantidad, precio, importe FROM lineas WHERE doc_id=%s", (doc_sel_row[0],))
                    for l in cur.fetchall():
                        cur.execute("INSERT INTO lineas (doc_id, descripcion, cantidad, precio, importe) VALUES (%s, %s, %s, %s, %s)", (nid, l[0], l[1], l[2], l[3]))
                    conn.commit()
                    conn.close()
                    st.success(f"Convertido a Factura {n_num}")
                    st.rerun()
        with bh3:
            if st.button("Borrar Documento", use_container_width=True):
                conn = get_conn()
                cur = conn.cursor()
                cur.execute("DELETE FROM lineas WHERE doc_id=%s", (doc_sel_row[0],))
                cur.execute("DELETE FROM documentos WHERE id=%s", (doc_sel_row[0],))
                conn.commit()
                conn.close()
                st.rerun()
    else:
        st.info("No hay documentos que coincidan con el filtro.")

# ================= TAB 3: CATALOGO POR VIAS =================
with tab3:
    via_gestion = st.selectbox("Selecciona Via / Especialidad", VIAS, key="via_gestion")
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, codigo, descripcion, precio FROM catalogo WHERE categoria=%s ORDER BY codigo", (via_gestion,))
    items_cat = cur.fetchall()
    conn.close()

    with st.form("form_nuevo_cat", clear_on_submit=True):
        st.markdown(f"**Anadir nuevo concepto a {via_gestion}**")
        fc1, fc2 = st.columns([3, 1])
        c_desc = fc1.text_input("Descripcion")
        c_prec = fc2.number_input("Precio Ud (EUR)", value=0.0, step=1.0)
        if st.form_submit_button("Guardar en Catalogo"):
            if c_desc.strip():
                prefs = {"Fontaneria": "FONT", "Gas": "GAS", "Electricidad": "ELEC", "Mantenimientos Generales": "MANT"}
                pref = prefs[via_gestion]
                conn = get_conn()
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM catalogo WHERE codigo LIKE %s", (f"{pref}-%",))
                cod = f"{pref}-{cur.fetchone()[0] + 1:03d}"
                cur.execute("INSERT INTO catalogo (codigo, categoria, descripcion, precio) VALUES (%s, %s, %s, %s)", (cod, via_gestion, c_desc.strip(), c_prec))
                conn.commit()
                conn.close()
                st.rerun()

    if items_cat:
        st.dataframe([{"Codigo": x[1], "Descripcion": x[2], "Precio": f"{x[3]:.2f} EUR"} for x in items_cat], use_container_width=True, hide_index=True)
        cat_edit_map = {f"[{x[1]}] {x[2]} ({x[3]:.2f} EUR)": x for x in items_cat}
        sel_edit_c = st.selectbox("Editar o borrar concepto de esta via", list(cat_edit_map.keys()))
        item_c = cat_edit_map[sel_edit_c]
        ec1, ec2 = st.columns([3, 1])
        n_desc = ec1.text_input("Modificar descripcion", value=item_c[2], key="ed_cd")
        n_prec = ec2.number_input("Modificar precio", value=float(item_c[3]), step=1.0, key="ed_cp")
        bc1, bc2 = st.columns(2)
        if bc1.button("Actualizar Concepto", use_container_width=True):
            conn = get_conn()
            cur = conn.cursor()
            cur.execute("UPDATE catalogo SET descripcion=%s, precio=%s WHERE id=%s", (n_desc.strip(), n_prec, item_c[0]))
            conn.commit()
            conn.close()
            st.rerun()
        if bc2.button("Borrar Concepto", use_container_width=True):
            conn = get_conn()
            cur = conn.cursor()
            cur.execute("DELETE FROM catalogo WHERE id=%s", (item_c[0],))
            conn.commit()
            conn.close()
            st.rerun()

# ================= TAB 4: CLIENTES =================
with tab4:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, codigo, nombre, nif, direccion, telefono, email FROM clientes ORDER BY codigo ASC")
    lista_cli = cur.fetchall()
    cur.execute("SELECT COALESCE(MAX(id), 0) FROM clientes")
    next_cli_num = cur.fetchone()[0] + 1
    conn.close()

    with st.form("form_nuevo_cli", clear_on_submit=True):
        st.markdown("**Registrar Nuevo Cliente**")
        cl_0, cl_a, cl_b = st.columns([1, 2, 1])
        cli_cod = cl_0.text_input("Codigo Cliente *", value=f"CLI-{next_cli_num:03d}")
        cli_nom = cl_a.text_input("Nombre / Empresa *")
        cli_nif = cl_b.text_input("NIF / CIF")
        cli_dir = st.text_input("Direccion")
        cl_c, cl_d = st.columns(2)
        cli_tel = cl_c.text_input("Telefono")
        cli_ema = cl_d.text_input("Email")
        if st.form_submit_button("Anadir Cliente"):
            if cli_nom.strip() and cli_cod.strip():
                conn = get_conn()
                cur = conn.cursor()
                try:
                    cur.execute("INSERT INTO clientes (codigo, nombre, nif, direccion, telefono, email) VALUES (%s, %s, %s, %s, %s, %s)",
                                (cli_cod.strip(), cli_nom.strip(), cli_nif.strip(), cli_dir.strip(), cli_tel.strip(), cli_ema.strip()))
                    conn.commit()
                    st.success(f"Cliente {cli_cod.strip()} creado.")
                    st.rerun()
                except Exception as e:
                    conn.rollback()
                    st.error(f"Ese codigo ya existe o hubo un error: {e}")
                finally:
                    conn.close()

    if lista_cli:
        st.dataframe([{"Codigo": x[1], "Nombre": x[2], "NIF": x[3], "Direccion": x[4], "Telefono": x[5], "Email": x[6]} for x in lista_cli], use_container_width=True, hide_index=True)
        cli_edit_map = {f"{x[1]} - {x[2]}": x for x in lista_cli}
        sel_cli_e = st.selectbox("Seleccionar cliente para editar o borrar", list(cli_edit_map.keys()), key="sel_cli_edit_box")
        c_row = cli_edit_map[sel_cli_e]
        cid_e = c_row[0]

        e0, ea, eb = st.columns([1, 2, 1])
        e_cod = e0.text_input("Codigo Cliente", value=c_row[1] or "", key=f"eccod_{cid_e}")
        e_nom = ea.text_input("Nombre", value=c_row[2] or "", key=f"ecn_{cid_e}")
        e_nif = eb.text_input("NIF", value=c_row[3] or "", key=f"ecnif_{cid_e}")
        e_dir = st.text_input("Direccion", value=c_row[4] or "", key=f"ecdir_{cid_e}")
        ec, ed = st.columns(2)
        e_tel = ec.text_input("Telefono", value=c_row[5] or "", key=f"ectel_{cid_e}")
        e_ema = ed.text_input("Email", value=c_row[6] or "", key=f"ecema_{cid_e}")

        b_cl1, b_cl2 = st.columns(2)
        if b_cl1.button("Guardar Cambios Cliente", use_container_width=True):
            conn = get_conn()
            cur = conn.cursor()
            try:
                cur.execute("UPDATE clientes SET codigo=%s, nombre=%s, nif=%s, direccion=%s, telefono=%s, email=%s WHERE id=%s",
                            (e_cod.strip(), e_nom.strip(), e_nif.strip(), e_dir.strip(), e_tel.strip(), e_ema.strip(), cid_e))
                conn.commit()
                st.success("Cliente actualizado.")
                st.rerun()
            except Exception as e:
                conn.rollback()
                st.error(f"Error al actualizar (revisa que el codigo no este repetido): {e}")
            finally:
                conn.close()
        if b_cl2.button("Borrar Cliente", use_container_width=True):
            conn = get_conn()
            cur = conn.cursor()
            cur.execute("DELETE FROM clientes WHERE id=%s", (cid_e,))
            conn.commit()
            conn.close()
            st.rerun()

# ================= TAB 5: MIS DATOS =================
with tab5:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT nombre, nif, direccion, telefono, email, iban FROM emisor WHERE id=1")
    em = cur.fetchone()
    conn.close()

    with st.form("form_emisor"):
        st.markdown("**Datos de cabecera de ANSIRE**")
        em_nom = st.text_input("Nombre / Razon Social", value=em[0] or "")
        em_nif = st.text_input("NIF / CIF", value=em[1] or "")
        em_dir = st.text_input("Direccion", value=em[2] or "")
        em_tel = st.text_input("Telefono", value=em[3] or "")
        em_ema = st.text_input("Email", value=em[4] or "")
        em_iba = st.text_input("IBAN", value=em[5] or "")
        if st.form_submit_button("Guardar Mis Datos"):
            conn = get_conn()
            cur = conn.cursor()
            cur.execute("UPDATE emisor SET nombre=%s, nif=%s, direccion=%s, telefono=%s, email=%s, iban=%s WHERE id=1",
                        (em_nom.strip(), em_nif.strip(), em_dir.strip(), em_tel.strip(), em_ema.strip(), em_iba.strip()))
            conn.commit()
            conn.close()
            st.success("Datos de empresa guardados.")

    st.divider()
    st.subheader("Zona de Reinicio (Limpiar pruebas)")
    st.caption("Usa estas opciones si quieres borrar las pruebas y empezar la numeracion desde cero (conservando tus datos de empresa y tu catalogo).")
    zr1, zr2 = st.columns(2)
    with zr1:
        confirm_docs = st.checkbox("Confirmar borrado de todos los documentos")
        if st.button("Borrar TODOS los Documentos (Reiniciar facturas/presupuestos)", use_container_width=True):
            if confirm_docs:
                conn = get_conn()
                cur = conn.cursor()
                cur.execute("TRUNCATE TABLE lineas, documentos RESTART IDENTITY")
                conn.commit()
                conn.close()
                st.success("Todos los documentos borrados y contadores a cero.")
                st.rerun()
            else:
                st.warning("Marca primero la casilla de confirmacion.")
    with zr2:
        confirm_cli = st.checkbox("Confirmar borrado de todos los clientes")
        if st.button("Borrar TODOS los Clientes (Reiniciar CLI-001)", use_container_width=True):
            if confirm_cli:
                conn = get_conn()
                cur = conn.cursor()
                cur.execute("TRUNCATE TABLE clientes RESTART IDENTITY")
                conn.commit()
                conn.close()
                st.success("Todos los clientes borrados y contador reiniciado a CLI-001.")
                st.rerun()
            else:
                st.warning("Marca primero la casilla de confirmacion.")
