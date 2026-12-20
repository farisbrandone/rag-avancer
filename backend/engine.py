"""Moteur `query_engine_rerank` (version 3_hybride_rerank du notebook)."""
import hashlib
import shutil
import threading

from llama_index.core import (
    Settings,
    SimpleDirectoryReader,
    StorageContext,
    VectorStoreIndex,
    load_index_from_storage,
)
from llama_index.core.node_parser import MarkdownNodeParser, SentenceWindowNodeParser
from llama_index.core.postprocessor import (
    MetadataReplacementPostProcessor,
    SentenceTransformerRerank,
)
from llama_index.core.schema import QueryBundle, TextNode
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.llms.openai_like import OpenAILike
from llama_index.readers.file import PDFReader

from . import config


def split_large_table(content, max_rows=40):
    """Découpe un tableau Markdown trop long en répétant son en-tête."""
    lines = content.strip().split("\n")
    separator = next(
        (i for i, line in enumerate(lines) if "|---" in line or "| ---" in line), None
    )
    if separator is None or len(lines) <= max_rows:
        return [content]
    header, rows = lines[: separator + 1], lines[separator + 1 :]
    return [
        "\n".join(header + rows[i : i + max_rows])
        for i in range(0, len(rows), max_rows)
    ]


def build_nodes():
    documents = SimpleDirectoryReader(
        input_files=[str(config.PDF_PATH)],
        file_extractor={".pdf": PDFReader(), ".PDF": PDFReader()},
    ).load_data()
    for document in documents:
        # file_path fait partie du texte vectorisé : on garde la valeur du notebook
        # pour obtenir les mêmes embeddings, quel que soit le dossier du projet.
        document.metadata["file_path"] = "data\\CHAP1.PDF"

    sentence_parser = SentenceWindowNodeParser.from_defaults(
        window_size=config.WINDOW_SIZE,
        window_metadata_key="window",
        original_text_metadata_key="original_text",
    )
    nodes = []
    for node in MarkdownNodeParser().get_nodes_from_documents(documents):
        content = node.get_content()
        if "|---" in content or "| ---" in content:
            nodes.extend(
                TextNode(text=part, metadata=node.metadata)
                for part in split_large_table(content)
            )
        else:
            nodes.extend(sentence_parser.get_nodes_from_documents([node]))
    return nodes


def _index_dir():
    """Un dossier par combinaison PDF + réglages : tout changement réindexe."""
    key = hashlib.sha256(config.PDF_PATH.read_bytes())
    key.update(f"{config.EMBED_MODEL}|{config.WINDOW_SIZE}|v1".encode())
    return config.STORAGE_DIR / key.hexdigest()[:16]


def load_or_build_index(embed_model):
    target = _index_dir()
    if target.exists():
        storage = StorageContext.from_defaults(persist_dir=str(target))
        return load_index_from_storage(storage, embed_model=embed_model)

    index = VectorStoreIndex(build_nodes(), embed_model=embed_model)
    # Écriture à côté puis renommage : jamais d'index à moitié écrit.
    partial = target.with_suffix(".partial")
    shutil.rmtree(partial, ignore_errors=True)
    index.storage_context.persist(persist_dir=str(partial))
    partial.rename(target)
    return index


class RagEngine:
    def __init__(self):
        if not config.API_KEY:
            raise RuntimeError("TOGETHER_API_KEY est absente du fichier .env.")
        llm = OpenAILike(
            model=config.LLM_MODEL,
            api_base=config.API_BASE,
            api_key=config.API_KEY,
            is_chat_model=True,
            max_tokens=config.MAX_TOKENS,
        )
        embed_model = HuggingFaceEmbedding(
            model_name=config.EMBED_MODEL,
            query_instruction="query: ",
            text_instruction="passage: ",
        )
        Settings.llm, Settings.embed_model = llm, embed_model

        self._query_engine = load_or_build_index(embed_model).as_query_engine(
            llm=llm,
            streaming=True,
            similarity_top_k=config.SIMILARITY_TOP_K,
            node_postprocessors=[
                MetadataReplacementPostProcessor(target_metadata_key="window"),
                SentenceTransformerRerank(
                    model=config.RERANK_MODEL, top_n=config.RERANK_TOP_N
                ),
            ],
        )
        # Les modèles locaux se partagent le CPU : une recherche à la fois.
        self._lock = threading.Lock()

    # retrieve() puis synthesize() est exactement ce que fait query() ; les
    # séparer permet d'envoyer les sources avant la rédaction.
    def retrieve(self, question):
        with self._lock:
            return self._query_engine.retrieve(QueryBundle(question))

    def stream_answer(self, question, nodes):
        response = self._query_engine.synthesize(QueryBundle(question), nodes)
        yield from response.response_gen
