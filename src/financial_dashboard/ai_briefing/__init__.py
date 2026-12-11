"""Salt-okunur AI brifing katmanı.

Deterministik analiz motorlarının çıktılarını Türkçe, kaynak işaretli brifinglere
dönüştürür. Motorlara, cache'e veya kanıt kurallarına yazamaz; işlem emri üretmez.
Sözleşme: docs/ai_briefing_contract.md
"""

from __future__ import annotations

__all__ = ["CONTRACT_VERSION"]

CONTRACT_VERSION = 1
