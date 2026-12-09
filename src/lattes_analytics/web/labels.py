"""Rótulos de interface (pt-BR) para os vocabulários analíticos."""

from __future__ import annotations

LABELS: dict[str, str] = {
    # Níveis do vínculo
    "level:MESTRADO_PROFISSIONAL": "Mestrado profissional",
    "level:MESTRADO_ACADEMICO": "Mestrado acadêmico",
    "level:MESTRADO": "Mestrado (modalidade não informada)",
    "level:DOUTORADO_PROFISSIONAL": "Doutorado profissional",
    "level:DOUTORADO": "Doutorado (modalidade não informada)",
    "level:POS_DOUTORADO": "Pós-doutorado",
    "level:OUTRO": "Outros/desconhecido",
    "level:DESCONHECIDO": "Nível não informado",
    "MESTRADO": "Mestrado",
    "DOUTORADO": "Doutorado",
    "OUTRO": "Outro",
    "DESCONHECIDO": "Desconhecido",
    # Situação curricular do vínculo
    "CONCLUSAO_IDENTIFICADA": "Conclusão identificada (Lattes)",
    "EM_ANDAMENTO_SEGUNDO_LATTES": "Em andamento segundo o Lattes",
    "INDETERMINADO": "Indeterminado",
    # Faixas de atualização
    "0-90": "0 a 90 dias",
    "91-180": "91 a 180 dias",
    "181-365": "181 a 365 dias",
    "366+": "366 dias ou mais",
    "futuro": "Data futura",
    "invalida": "Data inválida",
    "ausente": "Data ausente",
    "sem_curriculo": "Sem currículo associado",
    "sem-ano": "Ano ausente/inválido",
    # Perfis
    "todos": "Todos",
    "docente": "Docentes",
    "discente": "Discentes",
    # Orientações
    "CONCLUIDA": "Concluída",
    "EM_ANDAMENTO": "Em andamento",
    "POS-DOUTORADO": "Pós-doutorado",
    "GRADUACAO": "Graduação",
    "INICIACAO-CIENTIFICA": "Iniciação científica",
    "APERFEICOAMENTO-ESPECIALIZACAO": "Aperfeiçoamento/especialização",
    "OUTRA": "Outras",
    "DESCONHECIDA": "Categoria desconhecida",
    "ORIENTADOR": "Orientador(a)",
    "COORIENTADOR": "Coorientador(a)",
    "ID": "Identificado por ID",
    "EXTERNO_POR_ID": "Externo por ID",
    "CANDIDATO_NOMINAL": "Candidato nominal",
    "AMBIGUO": "Ambíguo",
    "CONFLITO": "Conflito ID/nome",
    "NAO_ASSOCIADO": "Não associado",
    "CONFIRMADO": "Vínculo confirmado",
    "INSUFICIENTE": "Informação insuficiente",
    "INCOMPATIVEL": "Incompatível",
    "CONFLITO_DE_CAMPOS": "Campos conflitantes",
    "NAO_APLICAVEL": "Não aplicável",
    "INSTITUCIONAL": "Institucional (CSV)",
    "INSTITUCIONAL_CORROBORADA": "Institucional corroborada (CSV + XML)",
    "CURRICULAR_ADICIONAL": "Curricular adicional (XML)",
    # Formação
    "ENSINO-FUNDAMENTAL-PRIMEIRO-GRAU": "Ensino fundamental",
    "ENSINO-MEDIO-SEGUNDO-GRAU": "Ensino médio",
    "CURSO-TECNICO-PROFISSIONALIZANTE": "Curso técnico/profissionalizante",
    "APERFEICOAMENTO": "Aperfeiçoamento",
    "ESPECIALIZACAO": "Especialização",
    "MESTRADO-PROFISSIONALIZANTE": "Mestrado profissional",
    "LIVRE-DOCENCIA": "Livre-docência",
    "RESIDENCIA-MEDICA": "Residência médica",
    "OUTROS": "Outros/desconhecido",
    "CONCLUIDO": "Concluído",
    "INCOMPLETO": "Incompleto",
    "INTERROMPIDO": "Interrompido",
    "AUSENTE": "Ausente",
    # Comparação de datas CSV x XML
    "igual": "CSV igual ao XML",
    "divergente": "CSV diverge do XML",
    "csv_conflitante": "Valores CSV conflitantes",
    "csv_invalida": "Data CSV inválida",
    "csv_ausente": "Data CSV ausente",
    "xml_indisponivel": "Data XML indisponível",
}


def label(key: object, namespace: str = "") -> str:
    if key is None:
        return "Desconhecido"
    text = str(key)
    if namespace and f"{namespace}:{text}" in LABELS:
        return LABELS[f"{namespace}:{text}"]
    return LABELS.get(text, text)
