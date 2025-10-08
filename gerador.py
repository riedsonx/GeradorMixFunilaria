# Gerador de Mix (Funilaria) com Interface Gráfica
# Versão 6.6 - Correção final de layout (rodapé e expansão de tela)

import tkinter as tk
from tkinter import ttk, messagebox, font
import math
import os
import sys
from itertools import product
from pulp import LpProblem, LpMinimize, LpVariable, lpSum, value, COIN_CMD, LpStatus, LpStatusOptimal
import pandas as pd
import datetime
import threading
import multiprocessing

# (Nenhuma alteração nas funções de lógica ou formatação)
def find_solver_path():
    try:
        if getattr(sys, 'frozen', False): base_path = os.path.dirname(sys.executable)
        else: base_path = os.path.dirname(os.path.abspath(__file__))
        solver_path = os.path.join(base_path, 'solverdir', 'cbc', 'win', 'i64', 'cbc.exe')
        if os.path.exists(solver_path): return solver_path
        else: messagebox.showerror("Erro Crítico", f"Pasta 'solverdir' não encontrada!\nCaminho: {solver_path}"); return None
    except Exception as e: messagebox.showerror("Erro Crítico", f"Exceção ao encontrar solver:\n{e}"); return None
MODELOS_ORDEM = { '226': 'Toro', '291': 'Rampage', '551': 'Compass', '598': 'Commander', '521': 'Renegade' }
def gerar_mix_otimizado(demanda_completa: dict):
    demanda_total_modelos = {model: data['total'] for model, data in demanda_completa.items()}
    total_demanda = sum(demanda_total_modelos.values())
    if total_demanda == 0: return None, "A demanda total não pode ser zero."
    total_mixes = math.ceil(total_demanda / 16)
    if total_mixes == 0: return None, "A demanda resulta em zero mixes."
    metas_por_mix = {model: demanda_total_modelos[model] / total_mixes for model in MODELOS_ORDEM.keys()}
    pisos_tetos = {model: (math.floor(meta), math.ceil(meta)) for model, meta in metas_por_mix.items()}
    combinacoes_possiveis = product(*[pisos_tetos[model] for model in MODELOS_ORDEM.keys()])
    receitas_validas = [dict(zip(MODELOS_ORDEM.keys(), combo)) for combo in combinacoes_possiveis if sum(combo) == 16]
    if not receitas_validas: return None, "Não foi possível gerar nenhuma receita de mix válida."
    prob = LpProblem("Otimizacao_Mix_Funilaria_Final", LpMinimize)
    MIN_REPETICOES, MAX_TIPOS_DE_MIX, M = 3, 5, total_mixes
    vars_receitas = LpVariable.dicts("Receita", range(len(receitas_validas)), 0, None, 'Integer')
    vars_uso_receita = LpVariable.dicts("UsoReceita", range(len(receitas_validas)), 0, 1, 'Integer')
    max_delta_var = LpVariable("Max_Delta_Individual", 0)
    prob += max_delta_var, "Minimizar_Max_Delta"
    producao_total_por_modelo = {model: lpSum(vars_receitas[i] * receitas_validas[i][model] for i in range(len(receitas_validas))) for model in MODELOS_ORDEM.keys()}
    prob += lpSum(vars_receitas) == total_mixes, "Total_de_Mixes"
    for model in MODELOS_ORDEM.keys():
        prob += producao_total_por_modelo[model] >= demanda_total_modelos[model], f"Nao_Faltar_{model}"
        prob += producao_total_por_modelo[model] - demanda_total_modelos[model] <= max_delta_var, f"Limite_Delta_{model}"
    for i in range(len(receitas_validas)):
        prob += vars_receitas[i] >= MIN_REPETICOES * vars_uso_receita[i], f"Min_Repeticoes_{i}"
        prob += vars_receitas[i] <= M * vars_uso_receita[i], f"Force_Uso_{i}"
    prob += lpSum(vars_uso_receita) <= MAX_TIPOS_DE_MIX, "Max_Tipos_de_Mix"
    cbc_path = find_solver_path()
    if cbc_path is None: return None, "Falha crítica: O motor de cálculo (solver) não foi encontrado."
    solver = COIN_CMD(msg=0, timeLimit=60, path=cbc_path)
    prob.solve(solver)
    status = prob.status
    if status != LpStatusOptimal: return None, f"Não foi possível encontrar uma solução ótima.\n\nMotivo: Problema matematicamente impossível (Status: {LpStatus[status]})."
    plano_de_mixes_base = sorted([{"receita": receitas_validas[i], "repeticoes": int(value(vars_receitas[i]))} for i in range(len(receitas_validas)) if value(vars_receitas[i]) > 0.1], key=lambda x: x['repeticoes'], reverse=True)
    producao_final = {model: sum(p['receita'][model] * p['repeticoes'] for p in plano_de_mixes_base) for model in MODELOS_ORDEM.keys()}
    resumo_df = pd.DataFrame({"Modelo": [f"{c} ({n})" for c, n in MODELOS_ORDEM.items()], "Demanda": list(demanda_total_modelos.values()), "Produção Planejada": [v for v in producao_final.values()]})
    resumo_df["Delta"] = resumo_df["Produção Planejada"] - resumo_df["Demanda"]
    total_producao_planejada = resumo_df["Produção Planejada"].sum()
    ta_alocado = {model: 0 for model in MODELOS_ORDEM.keys()}
    plano_de_mixes_detalhado = []
    for plano in plano_de_mixes_base:
        nova_receita = {}
        repeticoes_do_plano = plano['repeticoes']
        for model_code, total_slots in plano['receita'].items():
            demanda_ta_modelo = demanda_completa[model_code]['ta']
            producao_total_modelo = producao_final[model_code]
            ta_ratio = demanda_ta_modelo / producao_total_modelo if producao_total_modelo > 0 else 0
            ta_ideal_total_para_este_plano = (total_slots * repeticoes_do_plano) * ta_ratio
            ta_restante_geral = demanda_ta_modelo - ta_alocado[model_code]
            ta_a_alocar_neste_plano = min(round(ta_ideal_total_para_este_plano), ta_restante_geral)
            ta_alocado[model_code] += ta_a_alocar_neste_plano
            ta_por_mix = ta_a_alocar_neste_plano / repeticoes_do_plano if repeticoes_do_plano > 0 else 0
            ta_neste_mix_arredondado = round(ta_por_mix)
            tf_neste_mix = total_slots - ta_neste_mix_arredondado
            nova_receita[model_code] = {'total': total_slots, 'ta': ta_neste_mix_arredondado, 'tf': tf_neste_mix}
        plano_de_mixes_detalhado.append({'receita_detalhada': nova_receita, 'repeticoes': plano['repeticoes']})
    total_ta_demandado = sum(data['ta'] for data in demanda_completa.values())
    percentual_ta = (total_ta_demandado / total_producao_planejada) * 100 if total_producao_planejada > 0 else 0
    media_ta_por_mix = total_ta_demandado / total_mixes if total_mixes > 0 else 0
    analise_ta = {"total": total_ta_demandado, "percentual": percentual_ta, "media_por_mix": media_ta_por_mix}
    sequencia_final = []
    for plano in plano_de_mixes_base:
        for _ in range(plano['repeticoes']):
            for code, name in MODELOS_ORDEM.items(): sequencia_final.extend([f"{code} ({name})"] * plano["receita"][code])
    sequencia_df = pd.DataFrame(sequencia_final, columns=["Carroceria para Impostação"]); sequencia_df.index += 1
    return {"resumo": resumo_df, "plano_detalhado": plano_de_mixes_detalhado, "sequencia": sequencia_df, "analise_ta": analise_ta}, "Sucesso"
def formatar_plano_texto(plano_detalhado):
    if not plano_detalhado: return ""
    COL_WIDTH = 12
    header_parts = [f"{f'MIX {i+1} ({int(p['repeticoes'])})':<{COL_WIDTH}}" for i, p in enumerate(plano_detalhado)]
    texto_final = "".join(header_parts) + "\n" + "-" * (len(header_parts) * COL_WIDTH) + "\n"
    for code in MODELOS_ORDEM.keys():
        row_parts = [f"{str(p['receita_detalhada'][code]['total']):<{COL_WIDTH}}" for p in plano_detalhado]; texto_final += "".join(row_parts) + "\n"
    texto_final += "-" * (len(header_parts) * COL_WIDTH) + "\n"; footer_parts = [f"{'16':<{COL_WIDTH}}" for _ in plano_detalhado]
    texto_final += "".join(footer_parts); return texto_final
def criar_plano_dataframe(plano_detalhado):
    if not plano_detalhado: return pd.DataFrame()
    data = {f"MIX {i+1}": [int(p['repeticoes'])] + [p['receita_detalhada'][code]['total'] for code in MODELOS_ORDEM.keys()] + [16] for i, p in enumerate(plano_detalhado)}
    index_names = ["Repetições"] + list(MODELOS_ORDEM.values()) + ["Total"]; return pd.DataFrame(data, index=index_names)
def criar_plano_ta_tf_dataframe(plano_detalhado):
    if not plano_detalhado: return pd.DataFrame()
    data = {f"MIX {i+1} ({int(p['repeticoes'])})": [f"{d['total']} ({d['ta']} TA/{d['tf']} TF)" for code, d in p['receita_detalhada'].items()] for i, p in enumerate(plano_detalhado)}
    index_names = list(MODELOS_ORDEM.values()); return pd.DataFrame(data, index=index_names)
def exportar_para_excel_engine(resultado: dict):
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S"); nome_arquivo = f"Plano_Producao_Funilaria_{timestamp}.xlsx"
    try:
        with pd.ExcelWriter(nome_arquivo, engine='openpyxl') as writer:
            resultado["resumo"].to_excel(writer, sheet_name="Resumo do Plano", index=False)
            analise_ta_df = pd.DataFrame([{"Métrica": "Volume Total de TAs Programado", "Valor": f'{resultado["analise_ta"]["total"]:.0f}'}, {"Métrica": "Representação sobre o Total (%)", "Valor": f'{resultado["analise_ta"]["percentual"]:.2f}%'}, {"Métrica": "Média de TAs por Mix de 16", "Valor": f'{resultado["analise_ta"]["media_por_mix"]:.2f}'}])
            worksheet = writer.sheets['Resumo do Plano']
            start_row = worksheet.max_row + 2
            analise_ta_df.to_excel(writer, sheet_name="Resumo do Plano", index=False, startrow=start_row, header=["Análise de Tetos Abertos (TA)", ""])
            criar_plano_dataframe(resultado["plano_detalhado"]).to_excel(writer, sheet_name="Plano de Mixes (Simples)")
            criar_plano_ta_tf_dataframe(resultado["plano_detalhado"]).to_excel(writer, sheet_name="Detalhes TA-TF")
            resultado["sequencia"].to_excel(writer, sheet_name="Sequência de Impostação")
        return True, nome_arquivo
    except Exception as e: return False, str(e)

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Gerador de Mix (Funilaria) v6.6")
        self.geometry("950x850")
        self.resultado_atual = None
        
        # --- ESTRUTURA DE LAYOUT CORRIGIDA ---
        # 1. Cria e posiciona o rodapé PRIMEIRO
        footer_frame = ttk.Frame(self)
        footer_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=(2,0))
        # Label centralizada dentro do rodapé
        ttk.Label(footer_frame, text="Desenvolvido pelo PDP Stellantis - Goiana", anchor=tk.CENTER).pack(fill=tk.X, padx=10, pady=4)

        # 2. Cria o container para a área rolável, que preencherá o resto
        scroll_container = ttk.Frame(self)
        scroll_container.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        main_canvas = tk.Canvas(scroll_container)
        main_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar = ttk.Scrollbar(scroll_container, orient=tk.VERTICAL, command=main_canvas.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        main_canvas.configure(yscrollcommand=scrollbar.set)
        
        self.content_frame = ttk.Frame(main_canvas, padding=10)
        frame_id = main_canvas.create_window((0,0), window=self.content_frame, anchor="nw")

        # 3. Funções de Bind para garantir que o conteúdo se expanda corretamente
        def _on_canvas_configure(event):
            main_canvas.itemconfig(frame_id, width=event.width)

        def _on_frame_configure(event):
            main_canvas.configure(scrollregion=main_canvas.bbox("all"))

        main_canvas.bind('<Configure>', _on_canvas_configure)
        self.content_frame.bind("<Configure>", _on_frame_configure)

        # --- ESTILOS E FONTES ---
        style = ttk.Style(self); style.theme_use("clam")
        try: default_font = font.nametofont("TkDefaultFont"); default_font.configure(family="Open Sans", size=10)
        except tk.TclError: default_font = font.nametofont("TkDefaultFont"); default_font.configure(family="Calibri", size=10)
        style.configure("TLabel", font=("Open Sans", 10)); style.configure("TButton", font=("Open Sans", 10, "bold"), padding=6); style.configure("TLabelframe.Label", font=("Open Sans", 11, "bold")); style.configure("Treeview.Heading", font=("Open Sans", 10, "bold"))
        style.configure("DarkBlue.TButton", background="#003366", foreground="white"); style.map("DarkBlue.TButton", background=[('active', '#004488')])
        style.configure("Green.TButton", background="#008000", foreground="white"); style.map("Green.TButton", background=[('active', '#009900')])
        
        # --- CONTEÚDO DO PROGRAMA (agora dentro do self.content_frame) ---
        input_frame = ttk.LabelFrame(self.content_frame, text="1. Inserir Demanda Diária", padding=(20, 10)); input_frame.pack(fill="x", pady=(0, 5))
        
        ttk.Label(input_frame, text="Volume Total", font=("Open Sans", 10, "bold")).grid(row=0, column=1, padx=5, pady=5)
        ttk.Label(input_frame, text="Volume Teto Aberto (TA)", font=("Open Sans", 10, "bold")).grid(row=0, column=2, padx=5, pady=5)

        self.entries = {}
        for i, (code, name) in enumerate(MODELOS_ORDEM.items()):
            row = i + 1
            ttk.Label(input_frame, text=f"{code} ({name}):").grid(row=row, column=0, padx=5, pady=5, sticky="w")
            entry_total = ttk.Entry(input_frame, width=15, font=("Open Sans", 10)); entry_total.grid(row=row, column=1, padx=5, pady=5)
            entry_ta = ttk.Entry(input_frame, width=20, font=("Open Sans", 10)); entry_ta.grid(row=row, column=2, padx=5, pady=5)
            self.entries[code] = {'total': entry_total, 'ta': entry_ta}

        controls_frame = ttk.Frame(self.content_frame); controls_frame.pack(fill="x", pady=5)
        output_frame = ttk.LabelFrame(self.content_frame, text="2. Resultado do Plano", padding=(20, 10)); output_frame.pack(fill="both", expand=True)

        self.generate_button = ttk.Button(controls_frame, text="Gerar Mix de Produção", command=self.run_generation_thread, style="DarkBlue.TButton"); self.generate_button.pack(side="left", padx=(0, 10))
        self.export_button = ttk.Button(controls_frame, text="Exportar para Excel", command=self.export, state="disabled", style="Green.TButton"); self.export_button.pack(side="left")
        self.status_label = ttk.Label(controls_frame, text="Pronto para gerar."); self.status_label.pack(side="right")
        
        self.tree = ttk.Treeview(output_frame, columns=("Modelo", "Demanda", "Planejado", "Delta"), show="headings", height=6)
        for col in ["Modelo", "Demanda", "Planejado", "Delta"]: self.tree.heading(col, text=col); self.tree.column(col, anchor="center")
        self.tree.column("Modelo", width=200, anchor="w"); self.tree.pack(fill="x", expand=False, pady=(0, 10))
        
        ta_frame = ttk.LabelFrame(output_frame, text="Análise de Tetos Abertos (TA)", padding=(15, 10)); ta_frame.pack(fill="x", pady=5)
        self.ta_total_label = ttk.Label(ta_frame, text="Volume Total de TAs Programado: -"); self.ta_total_label.pack(anchor="w")
        self.ta_percent_label = ttk.Label(ta_frame, text="Representação sobre o Total (%): -"); self.ta_percent_label.pack(anchor="w")
        self.ta_media_label = ttk.Label(ta_frame, text="Média de TAs por Mix de 16: -"); self.ta_media_label.pack(anchor="w")

        ttk.Label(output_frame, text="Plano de Mixes Detalhado (Formato Simples):").pack(anchor="w", pady=(10, 0))
        mono_font = font.Font(family="Courier New", size=10)
        self.plan_text = tk.Text(output_frame, height=10, wrap="none", font=mono_font); self.plan_text.pack(fill="both", expand=True, pady=(5,0))
    
    def run_generation_thread(self): self.generate_button.config(state="disabled"); self.export_button.config(state="disabled"); self.status_label.config(text="Calculando..."); threading.Thread(target=self.generate_mix).start()
    
    def generate_mix(self):
        demanda = {}
        try:
            for code, entry_dict in self.entries.items():
                total_val = int(entry_dict['total'].get() or 0)
                ta_val = int(entry_dict['ta'].get() or 0)
                if ta_val > total_val:
                    messagebox.showerror("Erro de Entrada", f"O volume de TA para o modelo {code} não pode ser maior que o volume total."); self.generate_button.config(state="normal"); return
                demanda[code] = {'total': total_val, 'ta': ta_val}
        except ValueError:
            messagebox.showerror("Erro de Entrada", "Por favor, insira apenas números inteiros."); self.status_label.config(text="Erro de entrada!"); self.generate_button.config(state="normal"); return
        
        [self.tree.delete(i) for i in self.tree.get_children()]
        self.plan_text.delete("1.0", tk.END)
        self.ta_total_label.config(text="Volume Total de TAs Programado: -"); self.ta_percent_label.config(text="Representação sobre o Total (%): -"); self.ta_media_label.config(text="Média de TAs por Mix de 16: -")

        resultado, status_msg = gerar_mix_otimizado(demanda)
        
        if resultado is not None:
            self.resultado_atual = resultado
            for _, row in resultado["resumo"].iterrows(): self.tree.insert("", "end", values=list(row))
            self.plan_text.insert("1.0", formatar_plano_texto(resultado["plano_detalhado"]))
            
            analise = resultado["analise_ta"]
            self.ta_total_label.config(text=f"Volume Total de TAs Programado: {analise['total']:.0f}")
            self.ta_percent_label.config(text=f"Representação sobre o Total (%): {analise['percentual']:.2f}%")
            self.ta_media_label.config(text=f"Média de TAs por Mix de 16: {analise['media_por_mix']:.2f}")
            
            self.status_label.config(text="Cálculo concluído!"); self.export_button.config(state="normal")

            if analise['media_por_mix'] > 4:
                messagebox.showwarning("Alerta de Média TA", f"Atenção: A média de Tetos Abertos por mix é de {analise['media_por_mix']:.2f}, que é superior ao limite de 4.0 permitido.")
        else:
            self.resultado_atual = None; self.status_label.config(text="Falha no cálculo."); messagebox.showwarning("Falha na Otimização", status_msg)
        
        self.generate_button.config(state="normal")

    def export(self):
        if self.resultado_atual:
            sucesso, mensagem = exportar_para_excel_engine(self.resultado_atual)
            if sucesso: messagebox.showinfo("Exportação Concluída", f"Arquivo '{mensagem}' foi salvo com sucesso!")
            else: messagebox.showerror("Erro de Exportação", f"Não foi possível salvar o arquivo.\n\nDetalhe: {mensagem}")
        else: messagebox.showwarning("Nenhum Resultado", "Não há dados para exportar.")

if __name__ == "__main__":
    multiprocessing.freeze_support()
    app = App()
    app.mainloop()