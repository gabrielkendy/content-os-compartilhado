"""Deterministic YouTube packaging analysis backed by the reference corpus."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from typing import Any

STOPWORDS = {
    "a", "ao", "aos", "as", "com", "como", "da", "das", "de", "do", "dos",
    "e", "em", "esse", "essa", "esta", "este", "eu", "mais", "na", "nas", "no",
    "nos", "o", "os", "ou", "para", "por", "que", "se", "sem", "seu", "sua",
    "um", "uma", "usar", "use", "voce", "the", "to", "and", "for", "with",
    "here", "how", "most", "new", "that", "this", "which", "you", "your",
}
TOKEN_ALIASES = {
    "agent": "agente", "agents": "agentes", "ai": "ia",
    "automation": "automacao", "automations": "automacoes",
    "productivity": "produtividade", "work": "trabalho", "workflow": "fluxo",
    "workflows": "fluxos", "voice": "voz", "design": "design",
}
BENEFIT_WORDS = {
    "aprenda", "automatizar", "como", "erros", "guia", "melhor", "passo", "segredo",
    "tutorial", "vale", "versus", "vs",
}
CLICKBAIT = {"chocante", "impossivel", "milagre", "ninguem", "urgente"}
CTA_WORDS = {"comente", "compartilhe", "inscreva", "inscreva-se", "link", "salve"}


def normalize_text(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9]+", " ", text).lower()).strip()


def content_tokens(value: Any) -> list[str]:
    return [
        TOKEN_ALIASES.get(token, token)
        for token in normalize_text(value).split()
        if token not in STOPWORDS and (len(token) >= 3 or token in {"ai", "ia"})
    ]


def _corpus_keywords(corpus: list[dict[str, Any]], topic_tokens: set[str]) -> list[dict[str, Any]]:
    if not topic_tokens:
        return []
    scores: dict[str, float] = defaultdict(float)
    coverage: dict[str, set[int]] = defaultdict(set)
    prepared = [
        (index, item, content_tokens(item.get("title")))
        for index, item in enumerate(corpus)
    ]
    strong_threshold = min(2, len(topic_tokens))
    matched = [row for row in prepared if len(set(row[2]) & topic_tokens) >= strong_threshold]
    if not matched:
        matched = [row for row in prepared if set(row[2]) & topic_tokens]
    if not matched:
        return []
    for index, item, tokens in matched:
        if not tokens:
            continue
        overlap = len(topic_tokens & set(tokens))
        relevance = 1.0 + overlap * 0.75
        priority = max(0, min(100, int(item.get("priority_score") or 0)))
        velocity = max(0.0, float(item.get("views_per_day") or 0))
        weight = relevance * (1.0 + priority / 100.0 + math.log10(velocity + 1) / 4.0)
        phrases = set(tokens)
        phrases.update(" ".join(pair) for pair in zip(tokens, tokens[1:]))
        for phrase in phrases:
            scores[phrase] += weight
            coverage[phrase].add(index)
    ranked = sorted(scores, key=lambda value: (scores[value], len(coverage[value]), len(value)), reverse=True)
    return [
        {"keyword": phrase, "score": round(scores[phrase], 1), "references": len(coverage[phrase])}
        for phrase in ranked[:12]
    ]


def _title_score(topic: str, title: str) -> tuple[int, list[str]]:
    normalized_title = normalize_text(title)
    normalized_topic = normalize_text(topic)
    length = len(title.strip())
    score, feedback = 0, []
    if title.strip():
        score += 10
    if 40 <= length <= 70:
        score += 25
        feedback.append("Comprimento forte para leitura em desktop e mobile.")
    elif length < 40:
        feedback.append("Acrescente contexto ou benefício; o título está curto.")
    else:
        feedback.append("Encurte para reduzir o risco de corte na busca e na home.")
    if normalized_topic and normalized_topic in normalized_title:
        score += 25
        feedback.append("A palavra-chave principal aparece de forma clara.")
    else:
        feedback.append("Inclua a palavra-chave principal, de preferência na primeira metade.")
    words = set(normalized_title.split())
    if words & BENEFIT_WORDS:
        score += 15
        feedback.append("O título comunica utilidade ou transformação.")
    else:
        feedback.append("Explicite o ganho: como fazer, evitar erros ou obter um resultado.")
    if re.search(r"\d|:|\?|\bvs\b", title, re.IGNORECASE):
        score += 10
    else:
        feedback.append("Considere especificidade: número, contraste ou pergunta concreta.")
    if not words & CLICKBAIT:
        score += 15
    else:
        feedback.append("Remova promessa sensacionalista que não possa ser demonstrada.")
    return min(score, 100), feedback


def _description_score(topic: str, description: str) -> tuple[int, list[str]]:
    normalized_topic = normalize_text(topic)
    normalized = normalize_text(description)
    score, feedback = 0, []
    if description.strip():
        score += 10
    if len(description.strip()) >= 120:
        score += 25
        feedback.append("A descrição já oferece contexto suficiente.")
    else:
        feedback.append("Escreva ao menos 120 caracteres úteis antes de links e créditos.")
    if normalized_topic and normalized_topic in normalize_text(description[:180]):
        score += 25
        feedback.append("A palavra-chave principal aparece no trecho inicial.")
    else:
        feedback.append("Leve a palavra-chave principal para os primeiros 180 caracteres.")
    words = set(normalized.split())
    if words & CTA_WORDS:
        score += 15
        feedback.append("Há uma chamada para ação.")
    else:
        feedback.append("Inclua uma chamada para inscrição, comentário ou próximo vídeo.")
    if "passo a passo" in normalized or "neste video" in normalized:
        score += 10
    else:
        feedback.append("Antecipe o que a pessoa vai aprender neste vídeo.")
    if len(description.strip()) >= 300:
        score += 15
    else:
        feedback.append("Depois do resumo inicial, adicione capítulos, recursos e links citados.")
    return min(score, 100), feedback


def _title_ideas(topic: str, keywords: list[dict[str, Any]]) -> list[str]:
    label = " ".join(str(topic or "Nova pauta").split())[:90]
    supporting = next((entry["keyword"] for entry in keywords if entry["keyword"] != normalize_text(label)), "na prática")
    return [
        f"{label}: como usar na prática (passo a passo)",
        f"{label} vale a pena? Teste honesto e resultados",
        f"7 erros ao usar {label} — e como evitar",
        f"Como começar com {label} sem complicação",
        f"{label}: o guia que eu gostaria de ter antes",
    ] if supporting else []


def _related_ideas(topic: str, corpus: list[dict[str, Any]]) -> list[dict[str, Any]]:
    topic_tokens = set(content_tokens(topic))
    ranked = []
    for item in corpus:
        title_tokens = set(content_tokens(item.get("title")))
        overlap = len(topic_tokens & title_tokens)
        if overlap == 0:
            continue
        priority = max(0, min(100, int(item.get("priority_score") or 0)))
        velocity = max(0.0, float(item.get("views_per_day") or 0))
        rank = overlap * 100 + priority + min(math.log10(velocity + 1) * 8, 40)
        ranked.append((rank, item))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [
        {
            "id": int(item["id"]),
            "title": str(item.get("title") or "Sem título")[:500],
            "channel": str(item.get("channel") or "Referência")[:200],
            "url": str(item.get("url") or ""),
            "priority_score": max(0, min(100, int(item.get("priority_score") or 0))),
        }
        for _rank, item in ranked[:6]
    ]


def analyze_youtube_package(
    topic: str,
    title: str,
    description: str,
    corpus: list[dict[str, Any]],
) -> dict[str, Any]:
    """Score a proposed package and mine keyword opportunities from monitored videos."""
    topic = " ".join(str(topic or "").split())[:200]
    title = " ".join(str(title or "").split())[:200]
    description = str(description or "")[:10_000]
    if not topic:
        raise ValueError("Informe o tema principal do vídeo")
    topic_tokens = set(content_tokens(topic))
    keywords = _corpus_keywords(corpus, topic_tokens)
    related_ideas = _related_ideas(topic, corpus)
    evidence_available = bool(related_ideas)
    title_score, title_feedback = _title_score(topic, title)
    description_score, description_feedback = _description_score(topic, description)
    return {
        "topic": topic,
        "title_score": title_score,
        "description_score": description_score,
        "overall_score": round(title_score * 0.55 + description_score * 0.45),
        "title_feedback": title_feedback,
        "description_feedback": description_feedback,
        "keywords": keywords,
        "title_ideas": _title_ideas(topic, keywords),
        "related_ideas": related_ideas,
        "evidence": {
            "available": evidence_available,
            "matched_references": len(related_ideas),
            "message": (
                "Evidência encontrada no radar local."
                if evidence_available
                else "Evidência insuficiente: nenhum título monitorado corresponde lexicalmente ao tema."
            ),
        },
        "corpus_size": len(corpus),
        "method": "Sinais do radar local: relevância lexical, score editorial e visualizações por dia.",
    }
