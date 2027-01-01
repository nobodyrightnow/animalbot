from pathlib import Path
import inflect

ROOT = Path(__file__).resolve().parent.parent

COL = ROOT / "data" / "col"
DB = ROOT / "data" / "db"

DB_NAME = "animals.db"

# PROMPT_VARIANT can be one of:
# - "fullTaxonomy"
# - "fullTaxonomyWithCommon"
# - "scientificWithCommon"

PROMPT_VARIANT = "fullTaxonomy"

# MODEL_ID can be one of:
# - "bioclip1"
# - "bioclip2"
# - "bioclip2_5"

MODEL_ID = "bioclip1"

# Start with a lower number first
# to avoid OOM errors. Monitor GPU memory usage
# during embedding generation and increase accordingly.
TAXA_BATCH = 256
# openCLIP template prompts
PROMPT_VARIANT_TEMPLATES = {
    "common": [
        lambda c: f"a photograph of {article(c)}",
        lambda c: f"an image of {article(c)}",
        lambda c: f"a wildlife photo of {article(c)}",
        lambda c: f"a close-up photograph of {article(c)}",
        lambda c: f"a side profile photograph of {article(c)}",
        lambda c: f"a front-facing photograph of {article(c)}",
        lambda c: f"a photograph of {article(c)} from behind",
        lambda c: f"a three-quarter view photograph of {article(c)}",
    ],
    "scientific": [
        lambda c: f"a photograph of {c}",
        lambda c: f"an image of {c}",
        lambda c: f"a wildlife photo of {c}",
        lambda c: f"a close-up photograph of {c}",
        lambda c: f"a side profile photograph of {c}",
        lambda c: f"a front-facing photograph of {c}",
        lambda c: f"a photograph of {c} from behind",
        lambda c: f"a three-quarter view photograph of {c}",
    ],
    "scientific_common": [
        lambda r, c: f"a photograph of {r}, commonly known as {article(c)}",
        lambda r, c: f"an image of {r}, commonly known as {article(c)}",
        lambda r, c: f"a wildlife photo of {r}, commonly known as {article(c)}",
        lambda r, c: f"a close-up photograph of {r}, commonly known as {article(c)}",
        lambda r, c: f"a side profile photograph of {r}, commonly known as {article(c)}",
        lambda r, c: f"a front-facing photograph of {r}, commonly known as {article(c)}",
        lambda r, c: f"a photograph of {r}, commonly known as {article(c)}, from behind",
        lambda r, c: f"a three-quarter view photograph of {r}, commonly known as {article(c)}",
    ]
}

a_an = inflect.engine()

def article(name):
    return a_an.a(name)


# The phyla themselves stay, but their children have includeAsChoice set to 0.
# This might be useful, for example, if someone uploads an image of a tapeworm
# it will probably still be able to classify it as a Nematode, without having to
# be species-accurate or give a completely wrong answer
# These may be completely removed entirely if they cause problems, or just don't work as intended
OMITTED_PHYLUM_CHILDREN = [
    "Dicyemida", # kidney parasites of cephalopods
    "Gastrotricha", # simple microscopic aquatic organisms
    "Gnathostomulida", # nearly microscopic marine animals similar to flatworms
    "Kinorhyncha", # tiny marine invertebrates that live in mud and sand
    "Loricifera", # tiny marine armored animals that attach themselves to sediment
    "Entoprocta", # tiny sessile aquatic invertebrates
    "Orthonectida", # microscopic parasites of marine invertebrates
    "Rotifera", # nearly microscopic zooplankton
    "Placozoa", # extremely simple microscopic organisms
    "Cycliophora", # microscopic commensal organisms found on lobsters' mouthparts. only found in 1995, probably very underrepresented
    "Nematoda", # nematodes; not a chance it would be able to distinguish them
    "Tardigrada", # microscopic relatives of arthropods
    "Xenacoelomorpha", # small marine flatworm-like animals
]


OMITTED_CLASS_CHILDREN = [
    # Myriapoda (subphylum)
    "Pauropoda", # tiny, pale, millipede-like arthropods
    "Symphyla" # pseudocentipedes
]

OMITTED_ORDERS = {
    # arachnida
    "Sarcoptiformes", # microscopic mites
}

OMITTED_FAMILIES = {
    # trombidiformes
    "Demodecidae", # microscopic mammalian mites
    "Tanaupodidae", # there is zero information on these guys
    "Allotanaupodidae", # also zero information
    "Tarsonemidae", # microscopic thread-footed mites
    "Tydeidae", # nearly microscopic soft-bodied mites
    "Veigaiidae", # microscopic free-living mites
}

OMITTED_GENUS_CHILDREN = [
    "Limnognathia", # the only genus making up Micrognathozoa. Going down to genus may help the model classify it, should they appear
]

