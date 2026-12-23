"""Find products of the price list in a text.

Plain code, no Claude: a price must come from the list, never from a guess.
"""
import math
import re
import unicodedata
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal


SIZE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(ml|cl|kg|gr|g|l)\b")
IN_BASE_UNIT = {"ml": 1, "cl": 10, "l": 1000, "g": 1, "gr": 1, "kg": 1000}

# Words around a product name that say nothing about which product it is.
IGNORED = set("""
a an and the of for in to on at by per or with your our we us you is are it
be can do does what which how much many please price prices prix preis cost
offer quote list product products unit units case cases carton cartons box
boxes pallet pallets palette palettes truck trucks container piece pieces
pcs pc bottle bottles can cans eur euro euros usd exw fca fob cif cfr dap
ddp cpt cip incoterm delivered delivery confirm net vat each le la les de
des du et pour par der die das und pro pack packs
""".split())


def words_of(text: str) -> set[str]:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    sizes = set()

    def keep_size(match):
        amount = float(match[1].replace(",", ".")) * IN_BASE_UNIT[match[2]]
        sizes.add(
            f"{amount:g}{'ml' if match[2] in ('ml', 'cl', 'l') else 'g'}"
        )
        return " "

    # "6x33cl" and "2x100g" keep their size.
    text = SIZE.sub(keep_size, re.sub(r"(\d)\s*x\s*(\d)", r"\1x \2", text))
    words = {
        word for word in re.findall(r"[^\W_]+", text)
        if len(word) > 1 and word not in IGNORED and not word.isdigit()
    }

    return words | sizes


def _is_size(word: str) -> bool:
    return re.fullmatch(r"[\d.e+]+(ml|g)", word) is not None


class PriceMatcher:
    def __init__(self, products: list[dict]):
        self.products = [(product, words_of(product["name"]))
                         for product in products]
        seen = Counter(w for _, words in self.products for w in words)
        self.rarity = {
            word: math.log((len(products) + 1) / count)
            for word, count in seen.items()
        }
        self.unknown = math.log(len(products) + 1)

    def _weight(self, words: set[str]) -> float:
        return sum(self.rarity.get(word, self.unknown) for word in words)

    def match(self, text: str, limit: int = 6) -> dict:
        """The likely products for a short text such as "Nutella 750g".

        "sure" is only true when a single product fits everything.
        """
        wanted = words_of(text)
        sizes = {word for word in wanted if _is_size(word)}
        found = []

        for product, words in self.products:
            shared = wanted & words

            # A size alone, such as 330 ml, fits hundreds of products.
            if not shared - sizes:
                continue

            covered = self._weight(shared) / self._weight(wanted)

            if covered >= 0.5:
                extra = self._weight(words - wanted)
                found.append((round(covered, 6), round(-extra, 6), product,
                              words == wanted, sizes <= words))

        found.sort(key=lambda item: item[:2], reverse=True)
        exact = [item for item in found if item[3]]
        full = [item for item in found if item[0] >= 0.85 and item[4]]
        best = exact if exact else full

        return {
            "sure": len(best) == 1 and best[0][2]["unit_price"] is not None,
            "products": [item[2] for item in (
                best + [item for item in found if item not in best]
            )[:limit]]
        }

    def search(self, text: str, limit: int = 10) -> list[dict]:
        """Products mentioned anywhere in a longer text."""
        wanted = words_of(text)
        found = []

        for product, words in self.products:
            shared = {w for w in wanted & words if not _is_size(w)}

            if shared:
                found.append((
                    self._weight(wanted & words),
                    -self._weight(words - wanted),
                    product
                ))

        found.sort(key=lambda item: item[:2], reverse=True)

        return [item[2] for item in found[:limit]]


def _money(amount: Decimal) -> str:
    return str(amount.quantize(Decimal("0.01"), ROUND_HALF_UP))


def with_totals(product: dict) -> dict:
    """Add the case and pallet price, as text so nothing gets rounded."""
    price = product["unit_price"]
    unit = Decimal(str(price)) if price is not None else None
    case = (
        unit * product["units_per_case"]
        if unit is not None and product["units_per_case"] else None
    )
    pallet = (
        case * product["cases_per_pallet"]
        if case is not None and product["cases_per_pallet"] else None
    )

    # A unit price can have more than two decimals: keep them.
    exact = unit is not None and unit != unit.quantize(Decimal("0.01"))

    return {
        **product,
        "prices": {
            "unit": (
                None if unit is None
                else str(unit) if exact else _money(unit)
            ),
            "case": None if case is None else _money(case),
            "pallet": None if pallet is None else _money(pallet)
        }
    }
