import sqlite3
import hashlib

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


    # Inserir Admin Padrão (Login: admin | Senha: admin123)
    senha_admin = hashlib.sha256("admin123".encode()).hexdigest()
    cursor.execute('''
        INSERT OR IGNORE INTO usuarios (nome, login, senha, perfil)
        VALUES ('Administrador Agro J&L', 'admin', ?, 'admin')
    ''', (senha_admin,))

    # Inserir Vendedor Padrão (Login: vendedor | Senha: agrovendas)
    senha_vendedor = hashlib.sha256("agrovendas".encode()).hexdigest()
    cursor.execute('''
        INSERT OR IGNORE INTO usuarios (nome, login, senha, perfil)
        VALUES ('Vendedor Agro J&L', 'vendedor', ?, 'vendedor')
    ''', (senha_vendedor,))

    conn.commit()
    conn.close()

if __name__ == '__main__':
    criar_banco()
