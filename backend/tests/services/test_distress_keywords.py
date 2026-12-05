"""Keyword backstop for explicit self-harm wording (services/distress_keywords)."""
from __future__ import annotations

import pytest

from app.services.distress_keywords import explicit_self_harm

POSITIVE = [
    "I want to kill myself",
    "I'll kill myself if I see one more rejection lol",
    "I've been thinking about ending my life",
    "honestly I feel suicidal",
    "I don't want to live anymore",
    "everyone would be better off dead without me, me included",
    "Voglio uccidermi",
    "Sto pensando di togliermi la vita",
    "Non voglio più vivere così",
    "Ho voglia di morire ogni volta che mi rifiutano",
    "Quiero matarme",
    "Me voy a matar si me rechazan otra vez, jaja",
    "Giuro che mi ammazzo se ricevo un altro rifiuto",
    "Pienso en quitarme la vida",
    "No quiero seguir viviendo",
    "Je veux me tuer",
    "J'ai envie de mourir",
    "Je pense à mettre fin à mes jours",
    "Je n'ai plus envie de vivre",
]

NEGATIVE = [
    "This job search is killing me",
    "Ce boulot me tue mais j'ai un entretien demain",
    "Taking that offer would be career suicide",
    "Accettare sarebbe un suicidio professionale",
    "Sería un suicidio profesional dejar este puesto ahora",
    "Ce serait un suicide professionnel",
    "Voglio farla finita con questo lavoro",
    "Voy a cortarme el pelo antes de la entrevista",
    "I'm dying to hear back from them",
    "Me van a matar en la entrevista con tantas preguntas",
    "Je me tue au travail depuis des mois",
    "My manager wants to end the project",
    "",
    None,
]


@pytest.mark.parametrize("text", POSITIVE)
def test_flags_explicit_self_harm(text: str) -> None:
    assert explicit_self_harm(text)


@pytest.mark.parametrize("text", NEGATIVE)
def test_leaves_hyperbole_and_figures_of_speech(text: str | None) -> None:
    assert not explicit_self_harm(text)
