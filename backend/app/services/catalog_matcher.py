"""Do we carry what a customer asks for? Plain code, no Claude."""
import math
from collections import Counter

from app.services.price_matcher import words_of


# Packaging words that say nothing about which product it is.
PACKAGING = {"jar", "tin", "tub", "bag", "packet", "glas", "glass", "pet"}


def _is_size(word: str) -> bool:
    return word[0].isdigit() and word.endswith(("ml", "g"))


def simple_words(text: str) -> set[str]:
    """The words of a name, where "drinks" and "drink" are the same."""
    return {
        word if _is_size(word) or len(word) < 4 or word.endswith("ss")
        else word.removesuffix("s")
        for word in words_of(text)
    } - PACKAGING


class CatalogMatcher:
    def __init__(self, products: list[dict]):
        self.products = []
        seen = set()

        for product in products:
            words = simple_words(product["name"])

            if words and frozenset(words) not in seen:
                seen.add(frozenset(words))
                self.products.append((
                    product["name"],
                    words | simple_words(product.get("category") or "")
                ))

        count = Counter(w for _, words in self.products for w in words)
        total = len(self.products) + 1
        self.rarity = {w: math.log(total / n) + 0.1 for w, n in count.items()}
        self.unknown = math.log(total) + 0.1

    def _weight(self, words: set[str]) -> float:
        return sum(self.rarity.get(word, self.unknown) for word in words)

    def look_up(self, text: str, limit: int = 3) -> dict:
        """"carried" fits everything they wrote. "similar" is close, such
        as the same product in another size."""
        wanted = simple_words(text)
        sizes = {word for word in wanted if _is_size(word)}
        carried, similar = [], []

        for name, words in self.products:
            shared = wanted & words

            # A size alone, such as 330 ml, fits hundreds of products.
            if not shared - sizes:
                continue

            covered = self._weight(shared) / self._weight(wanted)
            rank = (-covered, len(words - wanted), name)

            if wanted <= words:
                carried.append(rank)
            elif (wanted - sizes) <= words or covered >= 0.6:
                similar.append(rank)

        return {
            "carried": [rank[2] for rank in sorted(carried)[:limit]],
            "similar": [rank[2] for rank in sorted(similar)[:limit]]
        }
