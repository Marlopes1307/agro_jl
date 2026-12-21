import sys
import os

# Protege o uvicorn contra erro de console None no modo --windowed
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

import sqlite3
import webbrowser
import threading
import time
import hashlib
import shutil
import unicodedata
from datetime import datetime
from typing import List, Optional
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
import uvicorn

app = FastAPI(title="Agro J&L PDV")

def caminho_recurso(relativo):
    base = getattr(sys, '_MEIPASS', os.path.abspath("."))
    return os.path.join(base, relativo)

def normalizar_texto(texto: str) -> str:
    if not texto:
        return ""
    nfkd = unicodedata.normalize('NFKD', str(texto))
    return "".join([c for c in nfkd if not unicodedata.combining(c)]).lower().strip()

def realizar_backup(motivo="auto"):
    try:
        if os.path.exists("agro_jl.db"):
            os.makedirs("backups", exist_ok=True)
            data_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
            destino = os.path.join("backups", f"agro_jl_{motivo}_{data_str}.db")
            shutil.copy2("agro_jl.db", destino)
            arquivos = sorted(
                [os.path.join("backups", f) for f in os.listdir("backups") if f.endswith(".db")],
                key=os.path.getmtime
            )
            while len(arquivos) > 15:
                os.remove(arquivos.pop(0))
    except Exception as e:
        print(f"Aviso ao gerar backup: {e}")
def criar_banco():
    conn = sqlite3.connect('agro_jl.db')
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            login TEXT UNIQUE NOT NULL,
            senha TEXT NOT NULL,
            perfil TEXT NOT NULL CHECK(perfil IN ('admin', 'vendedor'))
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS produtos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo_barras TEXT UNIQUE,
            nome TEXT NOT NULL,
            categoria TEXT,
            unidade TEXT NOT NULL CHECK(unidade IN ('UN', 'KG')),
            preco_custo REAL NOT NULL,
            preco_venda REAL NOT NULL,
            estoque_atual REAL NOT NULL,
            estoque_minimo REAL DEFAULT 5,
            data_validade TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS caixas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_id INTEGER,
            data_abertura DATETIME DEFAULT CURRENT_TIMESTAMP,
            valor_inicial REAL NOT NULL,
            data_fechamento DATETIME,
            valor_final_sistema REAL,
            valor_final_informado REAL,
            status TEXT DEFAULT 'aberto' CHECK(status IN ('aberto', 'fechado')),
            FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS vendas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            caixa_id INTEGER,
            vendedor_nome TEXT,
            cliente_nome TEXT,
            eh_entrega INTEGER DEFAULT 0,
            observacao TEXT,
            data_hora DATETIME DEFAULT CURRENT_TIMESTAMP,
            subtotal REAL NOT NULL,
            desconto REAL DEFAULT 0,
            total REAL NOT NULL,
            forma_pagamento TEXT NOT NULL,
            valor_recebido REAL DEFAULT 0,
            troco REAL DEFAULT 0,
            FOREIGN KEY (caixa_id) REFERENCES caixas(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS clientes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            telefone TEXT,
            cpf TEXT,
            endereco TEXT,
            nome_pet TEXT,
            especie_pet TEXT,
            observacoes TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS movimentacoes_caixa (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            caixa_id INTEGER,
            tipo TEXT NOT NULL CHECK(tipo IN ('suprimento', 'sangria')),
            valor REAL NOT NULL,
            motivo TEXT NOT NULL,
            data_hora DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (caixa_id) REFERENCES caixas(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS itens_venda (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            venda_id INTEGER,
            produto_id INTEGER,
            quantidade REAL NOT NULL,
            preco_unitario REAL NOT NULL,
            subtotal REAL NOT NULL,
            FOREIGN KEY (venda_id) REFERENCES vendas(id),
            FOREIGN KEY (produto_id) REFERENCES produtos(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS entradas_nota (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            numero_nota TEXT,
            fornecedor TEXT,
            data_entrada DATETIME DEFAULT CURRENT_TIMESTAMP,
            total_nota REAL NOT NULL,
            observacao TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS itens_entrada_nota (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entrada_id INTEGER,
            produto_id INTEGER,
            quantidade REAL NOT NULL,
            preco_custo_unitario REAL NOT NULL,
            subtotal REAL NOT NULL,
            FOREIGN KEY (entrada_id) REFERENCES entradas_nota(id),
            FOREIGN KEY (produto_id) REFERENCES produtos(id)
        )
    ''')
    for col_sql in [
        "ALTER TABLE vendas ADD COLUMN vendedor_nome TEXT",
        "ALTER TABLE vendas ADD COLUMN cliente_nome TEXT",
        "ALTER TABLE vendas ADD COLUMN eh_entrega INTEGER DEFAULT 0",
        "ALTER TABLE vendas ADD COLUMN observacao TEXT",
        "ALTER TABLE vendas ADD COLUMN subtotal REAL DEFAULT 0",
        "ALTER TABLE vendas ADD COLUMN desconto REAL DEFAULT 0"
    ]:
        try:
            cursor.execute(col_sql)
        except sqlite3.OperationalError:
            pass

    senha_admin = hashlib.sha256("admin123".encode()).hexdigest()
    cursor.execute('''
        INSERT OR IGNORE INTO usuarios (nome, login, senha, perfil)
        VALUES ('Administrador Agro J&L', 'admin', ?, 'admin')
    ''', (senha_admin,))

    senha_vendedor = hashlib.sha256("agrovendas".encode()).hexdigest()
    cursor.execute('''
        INSERT OR IGNORE INTO usuarios (nome, login, senha, perfil)
        VALUES ('Vendedor Agro J&L', 'vendedor', ?, 'vendedor')
    ''', (senha_vendedor,))

    conn.commit()
    conn.close()

criar_banco()
realizar_backup("inicio")

def get_db():
    conn = sqlite3.connect('agro_jl.db')
    conn.row_factory = sqlite3.Row
    return conn
class ItemVendaSchema(BaseModel):
    produto_id: int
    quantidade: float
    preco_unitario: float
    subtotal: float

class VendaSchema(BaseModel):
    vendedor_nome: str
    cliente_nome: Optional[str] = ""
    eh_entrega: bool = False
    observacao: Optional[str] = ""
    subtotal: float
    desconto: float = 0.0
    total: float
    forma_pagamento: str
    valor_recebido: float = 0.0
    troco: float = 0.0
    itens: List[ItemVendaSchema]

class AlterarPagamentoSchema(BaseModel):
    forma_pagamento: str

class ProdutoSchema(BaseModel):
    codigo_barras: str
    nome: str
    categoria: Optional[str] = "Geral"
    unidade: str
    preco_custo: float
    preco_venda: float
    estoque_atual: float
    estoque_minimo: float = 3.0
    data_validade: Optional[str] = None

class ConversaoGranelSchema(BaseModel):
    saco_id: int
    granel_id: int
    peso_kg: float

class ItemEntradaSchema(BaseModel):
    produto_id: int
    quantidade: float
    preco_custo: float
    preco_venda: Optional[float] = None
    data_validade: Optional[str] = None

class EntradaNotaSchema(BaseModel):
    numero_nota: Optional[str] = ""
    fornecedor: Optional[str] = ""
    observacao: Optional[str] = ""
    itens: List[ItemEntradaSchema]

class AbrirCaixaSchema(BaseModel):
    valor_inicial: float
    usuario_id: Optional[int] = 1

class MovimentacaoCaixaSchema(BaseModel):
    tipo: str
    valor: float
    motivo: str

class FecharCaixaSchema(BaseModel):
    valor_informado: float

class LoginSchema(BaseModel):
    login: str
    senha: str

class NovoUsuarioSchema(BaseModel):
    nome: str
    login: str
    senha: str
    perfil: str

class ClienteSchema(BaseModel):
    nome: str
    telefone: Optional[str] = ""
    cpf: Optional[str] = ""
    endereco: Optional[str] = ""
    nome_pet: Optional[str] = ""
    especie_pet: Optional[str] = ""
    observacoes: Optional[str] = ""

@app.get("/")
async def pagina_login():
    return FileResponse(caminho_recurso("templates/login.html"))

@app.get("/pdv")
async def pagina_pdv():
    return FileResponse(caminho_recurso("templates/pdv.html"))

@app.get("/produtos")
async def pagina_produtos():
    return FileResponse(caminho_recurso("templates/produtos.html"))

@app.get("/caixa")
async def pagina_caixa():
    return FileResponse(caminho_recurso("templates/caixa.html"))

@app.get("/relatorios")
async def pagina_relatorios():
    return FileResponse(caminho_recurso("templates/relatorios.html"))

@app.get("/clientes")
async def pagina_clientes():
    return FileResponse(caminho_recurso("templates/clientes.html"))
@app.get("/api/produtos/buscar")
def buscar_produto(termo: str):
    conn = get_db()
    cursor = conn.cursor()
    termo_limpo = termo.strip()

    cursor.execute("SELECT * FROM produtos WHERE LOWER(codigo_barras) = LOWER(?)", (termo_limpo,))
    produto = cursor.fetchone()
    if produto:
        conn.close()
        return [dict(produto)]

    termo_norm = normalizar_texto(termo_limpo)
    cursor.execute("SELECT * FROM produtos ORDER BY nome ASC")
    todos = [dict(row) for row in cursor.fetchall()]
    conn.close()

    resultados = [
        p for p in todos
        if termo_norm in normalizar_texto(p["nome"])
        or termo_norm in normalizar_texto(p["codigo_barras"])
    ]
    return resultados[:20]

@app.get("/api/produtos")
def listar_produtos():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM produtos ORDER BY nome ASC")
    produtos = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return produtos

@app.post("/api/produtos")
def criar_produto(prod: ProdutoSchema):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO produtos (codigo_barras, nome, categoria, unidade, preco_custo, preco_venda, estoque_atual, estoque_minimo, data_validade)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (prod.codigo_barras, prod.nome, prod.categoria, prod.unidade, prod.preco_custo, prod.preco_venda, prod.estoque_atual, prod.estoque_minimo, prod.data_validade))
        conn.commit()
        return {"mensagem": "Produto cadastrado com sucesso!"}
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="Já existe um produto com este código de barras.")
    finally:
        conn.close()

@app.put("/api/produtos/{produto_id}")
def atualizar_produto(produto_id: int, prod: ProdutoSchema):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE produtos SET codigo_barras=?, nome=?, categoria=?, unidade=?, preco_custo=?, preco_venda=?, estoque_atual=?, estoque_minimo=?, data_validade=?
            WHERE id=?
        ''', (prod.codigo_barras, prod.nome, prod.categoria, prod.unidade, prod.preco_custo, prod.preco_venda, prod.estoque_atual, prod.estoque_minimo, prod.data_validade, produto_id))
        conn.commit()
        return {"mensagem": "Produto atualizado!"}
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="Código de barras já utilizado em outro produto.")
    finally:
        conn.close()

@app.delete("/api/produtos/{produto_id}")
def deletar_produto(produto_id: int):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM produtos WHERE id=?", (produto_id,))
    conn.commit()
    conn.close()
    return {"mensagem": "Produto removido."}

@app.post("/api/produtos/converter-granel")
def converter_saco_granel(dados: ConversaoGranelSchema):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT estoque_atual FROM produtos WHERE id=?", (dados.saco_id,))
        saco = cursor.fetchone()
        if not saco or saco["estoque_atual"] < 1:
            raise HTTPException(status_code=400, detail="Estoque insuficiente do saco fechado.")

        cursor.execute("UPDATE produtos SET estoque_atual = estoque_atual - 1 WHERE id=?", (dados.saco_id,))
        cursor.execute("UPDATE produtos SET estoque_atual = estoque_atual + ? WHERE id=?", (dados.peso_kg, dados.granel_id))
        conn.commit()
        return {"mensagem": "Conversão realizada com sucesso!"}
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@app.post("/api/entradas-nota")
def registrar_entrada_nota(entrada: EntradaNotaSchema):
    if not entrada.itens:
        raise HTTPException(status_code=400, detail="Adicione pelo menos um produto na nota.")

    conn = get_db()
    cursor = conn.cursor()
    try:
        total_nota = sum(i.quantidade * i.preco_custo for i in entrada.itens)

        cursor.execute('''
            INSERT INTO entradas_nota (numero_nota, fornecedor, total_nota, observacao)
            VALUES (?, ?, ?, ?)
        ''', (entrada.numero_nota, entrada.fornecedor, total_nota, entrada.observacao))
        entrada_id = cursor.lastrowid

        for item in entrada.itens:
            subtotal = item.quantidade * item.preco_custo
            cursor.execute('''
                INSERT INTO itens_entrada_nota (entrada_id, produto_id, quantidade, preco_custo_unitario, subtotal)
                VALUES (?, ?, ?, ?, ?)
            ''', (entrada_id, item.produto_id, item.quantidade, item.preco_custo, subtotal))

            if item.preco_venda is not None and item.preco_venda > 0:
                cursor.execute('''
                    UPDATE produtos 
                    SET estoque_atual = estoque_atual + ?, 
                        preco_custo = ?, 
                        preco_venda = ?,
                        data_validade = COALESCE(?, data_validade)
                    WHERE id = ?
                ''', (item.quantidade, item.preco_custo, item.preco_venda, item.data_validade or None, item.produto_id))
            else:
                cursor.execute('''
                    UPDATE produtos 
                    SET estoque_atual = estoque_atual + ?, 
                        preco_custo = ?,
                        data_validade = COALESCE(?, data_validade)
                    WHERE id = ?
                ''', (item.quantidade, item.preco_custo, item.data_validade or None, item.produto_id))

        conn.commit()
        return {"mensagem": "Entrada de nota registrada e estoque atualizado!", "entrada_id": entrada_id}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@app.get("/api/entradas-nota")
def listar_entradas_nota():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT e.id, e.numero_nota, e.fornecedor, 
               strftime('%d/%m/%Y %H:%M', e.data_entrada) as data_formatada,
               e.total_nota,
               GROUP_CONCAT(p.nome || ' (+' || ie.quantidade || ' ' || p.unidade || ')', ', ') as itens_resumo
        FROM entradas_nota e
        LEFT JOIN itens_entrada_nota ie ON ie.entrada_id = e.id
        LEFT JOIN produtos p ON ie.produto_id = p.id
        GROUP BY e.id
        ORDER BY e.id DESC LIMIT 30
    ''')
    notas = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return notas
@app.post("/api/vendas")
def registrar_venda(venda: VendaSchema):
    if not venda.itens:
        raise HTTPException(status_code=400, detail="O carrinho está vazio.")

    conn = get_db()
    cursor = conn.cursor()

    try:
        cursor.execute("SELECT id FROM caixas WHERE status = 'aberto' ORDER BY id DESC LIMIT 1")
        caixa = cursor.fetchone()
        if not caixa:
            raise HTTPException(status_code=400, detail="Nenhum caixa aberto no momento.")
        caixa_id = caixa["id"]

        cursor.execute('''
            INSERT INTO vendas (
                caixa_id, vendedor_nome, cliente_nome, eh_entrega, observacao,
                subtotal, desconto, total, forma_pagamento, valor_recebido, troco
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            caixa_id, venda.vendedor_nome, venda.cliente_nome,
            1 if venda.eh_entrega else 0, venda.observacao,
            venda.subtotal, venda.desconto, venda.total,
            venda.forma_pagamento, venda.valor_recebido, venda.troco
        ))
        venda_id = cursor.lastrowid

        for item in venda.itens:
            cursor.execute('''
                INSERT INTO itens_venda (venda_id, produto_id, quantidade, preco_unitario, subtotal)
                VALUES (?, ?, ?, ?, ?)
            ''', (venda_id, item.produto_id, item.quantidade, item.preco_unitario, item.subtotal))

            cursor.execute('''
                UPDATE produtos SET estoque_atual = estoque_atual - ? WHERE id = ?
            ''', (item.quantidade, item.produto_id))

        conn.commit()
        return {"mensagem": "Venda registrada com sucesso!", "venda_id": venda_id}

    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@app.put("/api/vendas/{venda_id}/pagamento")
def alterar_forma_pagamento_venda(venda_id: int, dados: AlterarPagamentoSchema):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, total FROM vendas WHERE id = ?", (venda_id,))
    venda = cursor.fetchone()
    if not venda:
        conn.close()
        raise HTTPException(status_code=404, detail="Venda não encontrada.")

    if dados.forma_pagamento == "Dinheiro":
        cursor.execute('''
            UPDATE vendas 
            SET forma_pagamento = ?, valor_recebido = total, troco = 0 
            WHERE id = ?
        ''', (dados.forma_pagamento, venda_id))
    else:
        cursor.execute('''
            UPDATE vendas 
            SET forma_pagamento = ?, valor_recebido = 0, troco = 0 
            WHERE id = ?
        ''', (dados.forma_pagamento, venda_id))

    conn.commit()
    conn.close()
    return {"mensagem": "Forma de pagamento atualizada com sucesso!"}

@app.delete("/api/vendas/{venda_id}")
def excluir_venda_e_estornar_estoque(venda_id: int):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id FROM vendas WHERE id = ?", (venda_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Venda não encontrada.")

        cursor.execute("SELECT produto_id, quantidade FROM itens_venda WHERE venda_id = ?", (venda_id,))
        itens = cursor.fetchall()

        for item in itens:
            cursor.execute('''
                UPDATE produtos 
                SET estoque_atual = estoque_atual + ? 
                WHERE id = ?
            ''', (item["quantidade"], item["produto_id"]))

        cursor.execute("DELETE FROM itens_venda WHERE venda_id = ?", (venda_id,))
        cursor.execute("DELETE FROM vendas WHERE id = ?", (venda_id,))

        conn.commit()
        return {"mensagem": "Venda excluída e produtos devolvidos ao estoque!"}
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()
@app.get("/api/caixa/atual")
def status_caixa_atual():
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute("SELECT * FROM caixas WHERE status = 'aberto' ORDER BY id DESC LIMIT 1")
    caixa = cursor.fetchone()
    
    if not caixa:
        conn.close()
        return {"aberto": False}
    
    caixa_dict = dict(caixa)
    caixa_id = caixa_dict["id"]

    cursor.execute('''
        SELECT forma_pagamento, COALESCE(SUM(total), 0) as total
        FROM vendas WHERE caixa_id = ? GROUP BY forma_pagamento
    ''', (caixa_id,))
    vendas_pgto = {row["forma_pagamento"]: row["total"] for row in cursor.fetchall()}

    cursor.execute('''
        SELECT tipo, COALESCE(SUM(valor), 0) as total
        FROM movimentacoes_caixa WHERE caixa_id = ? GROUP BY tipo
    ''', (caixa_id,))
    movs = {row["tipo"]: row["total"] for row in cursor.fetchall()}

    cursor.execute("SELECT * FROM movimentacoes_caixa WHERE caixa_id = ? ORDER BY id DESC", (caixa_id,))
    historico_movs = [dict(row) for row in cursor.fetchall()]

    dinheiro_vendas = vendas_pgto.get("Dinheiro", 0.0)
    suprimentos = movs.get("suprimento", 0.0)
    sangrias = movs.get("sangria", 0.0)
    saldo_gaveta_esperado = caixa_dict["valor_inicial"] + dinheiro_vendas + suprimentos - sangrias

    conn.close()
    return {
        "aberto": True,
        "caixa": caixa_dict,
        "vendas_pgto": vendas_pgto,
        "suprimentos": suprimentos,
        "sangrias": sangrias,
        "saldo_gaveta_esperado": saldo_gaveta_esperado,
        "historico_movs": historico_movs
    }

@app.post("/api/caixa/abrir")
def abrir_caixa(dados: AbrirCaixaSchema):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM caixas WHERE status = 'aberto'")
    if cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=400, detail="Já existe um caixa aberto!")
    
    cursor.execute("INSERT INTO caixas (usuario_id, valor_inicial, status) VALUES (?, ?, 'aberto')", (dados.usuario_id, dados.valor_inicial))
    conn.commit()
    conn.close()
    return {"mensagem": "Caixa aberto com sucesso!"}

@app.post("/api/caixa/movimentacao")
def registrar_movimentacao(dados: MovimentacaoCaixaSchema):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM caixas WHERE status = 'aberto' ORDER BY id DESC LIMIT 1")
    caixa = cursor.fetchone()
    if not caixa:
        conn.close()
        raise HTTPException(status_code=400, detail="Nenhum caixa aberto.")
    
    cursor.execute('''
        INSERT INTO movimentacoes_caixa (caixa_id, tipo, valor, motivo)
        VALUES (?, ?, ?, ?)
    ''', (caixa["id"], dados.tipo, dados.valor, dados.motivo))
    conn.commit()
    conn.close()
    return {"mensagem": "Movimentação registrada!"}

@app.post("/api/caixa/fechar")
def fechar_caixa(dados: FecharCaixaSchema):
    status = status_caixa_atual()
    if not status["aberto"]:
        raise HTTPException(status_code=400, detail="Nenhum caixa aberto para fechar.")
    
    caixa_id = status["caixa"]["id"]
    esperado = status["saldo_gaveta_esperado"]
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE caixas 
        SET status = 'fechado', data_fechamento = CURRENT_TIMESTAMP, 
            valor_final_sistema = ?, valor_final_informado = ?
        WHERE id = ?
    ''', (esperado, dados.valor_informado, caixa_id))
    conn.commit()
    conn.close()
    
    realizar_backup("fechamento")
    return {"mensagem": "Caixa fechado e backup realizado com sucesso!", "diferenca": dados.valor_informado - esperado}

@app.post("/api/login")
def autenticar_usuario(dados: LoginSchema):
    conn = get_db()
    cursor = conn.cursor()
    senha_hash = hashlib.sha256(dados.senha.encode()).hexdigest()
    cursor.execute("SELECT id, nome, login, perfil FROM usuarios WHERE login = ? AND senha = ?", (dados.login, senha_hash))
    user = cursor.fetchone()
    conn.close()
    if not user:
        raise HTTPException(status_code=401, detail="Login ou senha incorretos.")
    return dict(user)

@app.get("/api/usuarios")
def listar_usuarios():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, nome, login, perfil FROM usuarios ORDER BY nome ASC")
    users = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return users

@app.post("/api/usuarios")
def criar_usuario(dados: NovoUsuarioSchema):
    conn = get_db()
    cursor = conn.cursor()
    senha_hash = hashlib.sha256(dados.senha.encode()).hexdigest()
    try:
        cursor.execute("INSERT INTO usuarios (nome, login, senha, perfil) VALUES (?, ?, ?, ?)",
                       (dados.nome, dados.login, senha_hash, dados.perfil))
        conn.commit()
        return {"mensagem": "Usuário cadastrado com sucesso!"}
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="Este login já está em uso.")
    finally:
        conn.close()

@app.delete("/api/usuarios/{usuario_id}")
def deletar_usuario(usuario_id: int):
    if usuario_id == 1:
        raise HTTPException(status_code=400, detail="O administrador principal não pode ser excluído.")
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM usuarios WHERE id = ?", (usuario_id,))
    conn.commit()
    conn.close()
    return {"mensagem": "Usuário removido."}
@app.get("/api/relatorios/resumo")
def obter_resumo_relatorios(data_inicio: str, data_fim: str):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        SELECT COUNT(*) as qtd_vendas,
               COALESCE(SUM(COALESCE(subtotal, total)), 0) as subtotal_geral,
               COALESCE(SUM(COALESCE(desconto, 0)), 0) as total_descontos,
               COALESCE(SUM(total), 0) as faturamento
        FROM vendas
        WHERE DATE(data_hora, 'localtime') BETWEEN ? AND ?
    ''', (data_inicio, data_fim))
    resumo_vendas = dict(cursor.fetchone())

    cursor.execute('''
        SELECT COALESCE(SUM(iv.quantidade * p.preco_custo), 0) as custo_total
        FROM itens_venda iv
        JOIN vendas v ON iv.venda_id = v.id
        JOIN produtos p ON iv.produto_id = p.id
        WHERE DATE(v.data_hora, 'localtime') BETWEEN ? AND ?
    ''', (data_inicio, data_fim))
    custo_total = cursor.fetchone()["custo_total"]
    resumo_vendas["lucro_estimado"] = resumo_vendas["faturamento"] - custo_total

    cursor.execute('''
        SELECT forma_pagamento, COUNT(*) as qtd, COALESCE(SUM(total), 0) as total
        FROM vendas
        WHERE DATE(data_hora, 'localtime') BETWEEN ? AND ?
        GROUP BY forma_pagamento
        ORDER BY total DESC
    ''', (data_inicio, data_fim))
    por_pagamento = [dict(row) for row in cursor.fetchall()]

    cursor.execute('''
        SELECT vendedor_nome, COUNT(*) as qtd, COALESCE(SUM(total), 0) as total
        FROM vendas
        WHERE DATE(data_hora, 'localtime') BETWEEN ? AND ?
        GROUP BY vendedor_nome
        ORDER BY total DESC
    ''', (data_inicio, data_fim))
    por_vendedor = [dict(row) for row in cursor.fetchall()]

    cursor.execute('''
        SELECT id, strftime('%d/%m/%Y %H:%M', data_hora, 'localtime') as data_formatada,
               vendedor_nome, cliente_nome, eh_entrega, forma_pagamento,
               COALESCE(subtotal, total) as subtotal,
               COALESCE(desconto, 0) as desconto,
               total
        FROM vendas
        WHERE DATE(data_hora, 'localtime') BETWEEN ? AND ?
        ORDER BY id DESC
    ''', (data_inicio, data_fim))
    ultimas_vendas = [dict(row) for row in cursor.fetchall()]

    conn.close()
    return {
        "resumo": resumo_vendas,
        "por_pagamento": por_pagamento,
        "por_vendedor": por_vendedor,
        "ultimas_vendas": ultimas_vendas
    }

@app.get("/api/relatorios/produtos-vendidos")
def obter_relatorio_produtos_vendidos(data_inicio: str, data_fim: str, busca: Optional[str] = ""):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        SELECT p.codigo_barras, p.nome, p.categoria, p.unidade,
               COALESCE(SUM(iv.quantidade), 0) as qtd_vendida,
               COALESCE(SUM(iv.quantidade * p.preco_custo), 0) as custo_total,
               COALESCE(SUM(iv.subtotal), 0) as total_faturado
        FROM itens_venda iv
        JOIN vendas v ON iv.venda_id = v.id
        JOIN produtos p ON iv.produto_id = p.id
        WHERE DATE(v.data_hora, 'localtime') BETWEEN ? AND ?
        GROUP BY p.id, p.codigo_barras, p.nome, p.categoria, p.unidade
        ORDER BY qtd_vendida DESC
    ''', (data_inicio, data_fim))

    itens = [dict(row) for row in cursor.fetchall()]
    conn.close()

    if busca and busca.strip():
        termo_norm = normalizar_texto(busca)
        itens = [
            i for i in itens
            if termo_norm in normalizar_texto(i["nome"])
            or termo_norm in normalizar_texto(i["codigo_barras"])
        ]

    total_faturado = sum(i["total_faturado"] for i in itens)
    total_custo = sum(i["custo_total"] for i in itens)

    return {
        "itens": itens,
        "total_produtos_distintos": len(itens),
        "total_faturado": total_faturado,
        "total_custo": total_custo,
        "lucro_total": total_faturado - total_custo
    }

@app.get("/api/relatorios/produtos-falta")
def obter_relatorio_produtos_falta(tipo: Optional[str] = "todos", categoria: Optional[str] = "Todas"):
    conn = get_db()
    cursor = conn.cursor()

    query = """
        SELECT id, codigo_barras, nome, categoria, unidade, 
               preco_custo, preco_venda, estoque_atual, estoque_minimo
        FROM produtos
        WHERE 1=1
    """
    params = []

    if tipo == "zerados":
        query += " AND estoque_atual <= 0"
    elif tipo == "minimo":
        query += " AND estoque_atual > 0 AND estoque_atual <= estoque_minimo"
    else:
        query += " AND estoque_atual <= estoque_minimo"

    if categoria and categoria != "Todas":
        query += " AND categoria = ?"
        params.append(categoria)

    query += " ORDER BY estoque_atual ASC, nome ASC"
    cursor.execute(query, params)
    produtos = [dict(row) for row in cursor.fetchall()]
    conn.close()

    return {
        "produtos": produtos,
        "total_itens": len(produtos),
        "qtd_zerados": sum(1 for p in produtos if p["estoque_atual"] <= 0)
    }

@app.get("/api/relatorios/balanco")
def obter_relatorio_balanco(categoria: Optional[str] = "Todas", apenas_baixo: bool = False, busca: Optional[str] = ""):
    conn = get_db()
    cursor = conn.cursor()

    query = """
        SELECT id, codigo_barras, nome, categoria, unidade, 
               preco_custo, preco_venda, estoque_atual, estoque_minimo, data_validade 
        FROM produtos 
        WHERE 1=1
    """
    params = []

    if categoria and categoria != "Todas":
        query += " AND categoria = ?"
        params.append(categoria)

    if apenas_baixo:
        query += " AND estoque_atual <= estoque_minimo"

    query += " ORDER BY nome ASC"
    cursor.execute(query, params)
    produtos = [dict(row) for row in cursor.fetchall()]

    if busca and busca.strip():
        termo_norm = normalizar_texto(busca)
        produtos = [
            p for p in produtos
            if termo_norm in normalizar_texto(p["nome"])
            or termo_norm in normalizar_texto(p["codigo_barras"])
        ]

    total_custo = sum(p["estoque_atual"] * p["preco_custo"] for p in produtos if p["estoque_atual"] > 0)
    total_venda = sum(p["estoque_atual"] * p["preco_venda"] for p in produtos if p["estoque_atual"] > 0)

    conn.close()
    return {
        "produtos": produtos,
        "total_itens": len(produtos),
        "valor_total_custo": total_custo,
        "valor_total_venda": total_venda
    }

@app.get("/api/clientes")
def listar_clientes():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM clientes ORDER BY nome ASC")
    clientes = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return clientes

@app.get("/api/clientes/historico")
def historico_compras_cliente(nome: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT v.id, strftime('%d/%m/%Y %H:%M', v.data_hora) as data_formatada,
               v.total, v.forma_pagamento, v.eh_entrega,
               GROUP_CONCAT(p.nome || ' (' || iv.quantidade || ' ' || p.unidade || ')', ', ') as itens
        FROM vendas v
        LEFT JOIN itens_venda iv ON iv.venda_id = v.id
        LEFT JOIN produtos p ON iv.produto_id = p.id
        WHERE v.cliente_nome = ?
        GROUP BY v.id
        ORDER BY v.id DESC LIMIT 20
    ''', (nome.strip(),))
    historico = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return historico

@app.post("/api/clientes")
def criar_cliente(cli: ClienteSchema):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO clientes (nome, telefone, cpf, endereco, nome_pet, especie_pet, observacoes)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (cli.nome, cli.telefone, cli.cpf, cli.endereco, cli.nome_pet, cli.especie_pet, cli.observacoes))
    conn.commit()
    conn.close()
    return {"mensagem": "Cliente cadastrado com sucesso!"}

@app.put("/api/clientes/{cliente_id}")
def atualizar_cliente(cliente_id: int, cli: ClienteSchema):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE clientes SET nome=?, telefone=?, cpf=?, endereco=?, nome_pet=?, especie_pet=?, observacoes=?
        WHERE id=?
    ''', (cli.nome, cli.telefone, cli.cpf, cli.endereco, cli.nome_pet, cli.especie_pet, cli.observacoes, cliente_id))
    conn.commit()
    conn.close()
    return {"mensagem": "Cliente atualizado!"}

@app.delete("/api/clientes/{cliente_id}")
def deletar_cliente(cliente_id: int):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM clientes WHERE id=?", (cliente_id,))
    conn.commit()
    conn.close()
    return {"mensagem": "Cliente removido."}

def abrir_navegador():
    time.sleep(1.2)
    webbrowser.open("http://127.0.0.1:8000")

if __name__ == "__main__":
    threading.Thread(target=abrir_navegador, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=8000, log_config=None, use_colors=False)
