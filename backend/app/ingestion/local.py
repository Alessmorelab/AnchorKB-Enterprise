"""离线演示使用字符二元组和英文单词，不请求模型服务。"""

import hashlib
import re

from langchain_core.embeddings import Embeddings


def terms(text: str) -> set[str]:
    result = set()
    for word in re.findall(r"[一-鿿]+|[a-z0-9_]+", text.lower()):
        if word[0] >= "一" and len(word) > 1:
            result.update(word[i : i + 2] for i in range(len(word) - 1))
        else:
            result.add(word)
    return result


class LocalEmbeddings(Embeddings):
    def embed_query(self, text: str) -> list[float]:
        vector = [0.0] * 1024
        for term in terms(text):
            digest = hashlib.blake2s(term.encode(), digest_size=4).digest()
            index = int.from_bytes(digest, "big") % len(vector)
            vector[index] += 1 if digest[0] & 1 else -1
        if not any(vector):
            vector[0] = 1
        return vector

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]
