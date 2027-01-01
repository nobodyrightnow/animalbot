import sqlite3
from config import DB, DB_NAME, PROMPT_VARIANT, MODEL_ID, PROMPT_VARIANT_TEMPLATES, TAXA_BATCH
import hashlib
from itertools import batched
from image_analyzer_bioclip import load_model
import torch
from math import ceil

def hash_prompts(prompt_list: list[str]) -> str:
    return hashlib.sha256(f"{MODEL_ID}|{('|'.join(prompt_list))}".encode()).hexdigest()

def create_tuples(rows: list):
    tuples = []
    
    for r in rows:
        prompts = []
        
        name = r["name"]
        
        taxonomy = ["Animalia"]
        for rank in ["Phylum", "Class", "torder", "Family", "Genus", "Species"]:
            if (rank == "torder" and r["torder"]):
                taxonomy.append(r[rank])
            elif (rank.lower() == r["rank"]):
                taxonomy.append(r['scientificName'])
                break
            elif (r[rank.lower()]):
                taxonomy.append(f"{rank}: {r[rank.lower()]}")
        taxonomy = '\n'.join(taxonomy)
        
        if (PROMPT_VARIANT == "fullTaxonomy"):
            prompts.append(taxonomy)
        elif (PROMPT_VARIANT == "fullTaxonomyWithCommon"):
            # check it has common name before committing to common templates
            if (name):
                for p in PROMPT_VARIANT_TEMPLATES["common"]:
                    prompts.append(p(name) + "\n" + taxonomy)
            # if it doesn't have common names, default to scientific templates        
            else:
                for p in PROMPT_VARIANT_TEMPLATES["scientific"]:
                    prompts.append(p(r["scientificName"]) + "\n" + taxonomy) 
        elif (PROMPT_VARIANT == "scientificWithCommon"):
            # check it has common names before committing to scientific_common templates
            if (name):
                for p in PROMPT_VARIANT_TEMPLATES["scientific_common"]:
                    prompts.append(p(r["scientificName"], name))
            # if it doesn't have common names, default to scientific templates
            else:
                for p in PROMPT_VARIANT_TEMPLATES["scientific"]:
                    prompts.append(p(r["scientificName"]))
        else:
            raise ValueError("Invalid PROMPT_VARIANT. See config for more information.")
        # hash new prompts and compare it to the stored hash
        hashed = hash_prompts(prompts)
        if (hashed != r["hash"]): # if they don't match, add the row with its hash and prompts to the list
            tuples.append((r["taxonID"], name, prompts, hashed))
    return tuples


def generate_embedding_rows(model, tokenizer, device, batch) -> list[tuple]:
    rows = []
    # Flatten all prompts into one list to tokenize most efficiently
    all_prompts = []
    for (taxonID, name, prompts, hashed) in batch:
        for p in prompts:
            all_prompts.append(p)
        
    tokens = tokenizer(all_prompts).to(device) # convert prompts to tokens on GPU (fastest)
    embeddings = model.encode_text(tokens) # convert the tokens to embeddings

    # normalize embeddings across their length; means comparisons will use direction, 
    # not magnitude. Also, keep dimensions is needed for division
    embeddings /= embeddings.norm(dim=-1, keepdim=True) # keepdim=True indicates to match every element in that 
                                                        # row with that number, allowing them to be divided element-wise

    # average embeddings per taxon
    i = 0
    for (taxonID, name, prompts, hashed) in batch:
        prompt_count = len(prompts)
        emb = embeddings[i:i+prompt_count]
        
        # average each taxon's prompts across the row and then normalize the result
        emb = emb.mean(dim=0)
        emb /= emb.norm()
        
        # convert emb into BLOB
        emb_blob = emb.cpu().numpy().astype("float32").tobytes()
        
        # build row
        rows.append((taxonID, name, PROMPT_VARIANT, MODEL_ID, hashed, emb_blob))

        i += prompt_count
    
    return rows

    
def update_embeddings():
    with sqlite3.connect(DB / DB_NAME) as conn:
        conn.row_factory = sqlite3.Row # allows indexing rows by column name

        print("Ensuring taxa query index")
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_taxa_embedding_filter
            ON Taxa (rank, includeAsChoice, phylum)
            """
        )
        conn.commit()
        
        # Only join vernacular names for prompt variants that use them.
        if PROMPT_VARIANT in ("fullTaxonomyWithCommon", "scientificWithCommon"):
            vernacular_join = """
            LEFT JOIN Vernacular v
                ON t.taxonID = v.taxonID
            """
            name_expression = "COALESCE(v.name, '')"
        else:
            vernacular_join = ""
            name_expression = "''"
            
        print("Querying rows")
        rows = conn.execute(
            f"""
            SELECT t.taxonID, t.rank, t.scientificName, 
                t.phylum, t.class, t.torder, t.family, t.genus,
                {name_expression} AS name, e.hash
            FROM Taxa t
            {vernacular_join}
            LEFT JOIN Embeddings e
            ON t.taxonID = e.taxonID
            AND {name_expression} = e.name
            AND e.promptVariant = ?
            AND e.modelID = ?
            WHERE t.includeAsChoice = 1
            AND t.rank = 'species'
            """,
            (PROMPT_VARIANT, MODEL_ID)
        ).fetchall()
        
        print("Preparing prompts")
        row_prompt_hash_tuples = create_tuples(rows)
        
        if not (row_prompt_hash_tuples):
            print("No taxa need new embeddings under this PROMPT_VARIANT and MODEL_ID combo.")
            return
        
        # initialize the model, tokenizer, etc.
        print("Setting up model and tokenizer")
        model, _, tokenizer, device = load_model()
        
        
        with torch.inference_mode():
            batch_num = 1
            total_batches = ceil(len(row_prompt_hash_tuples) / TAXA_BATCH)
            for batch in batched(row_prompt_hash_tuples, TAXA_BATCH):
                print(f"Encoding prompts and filling table ({batch_num}/{total_batches})")
                emb_rows = generate_embedding_rows(model, tokenizer, device, batch)
                
                conn.executemany(
                    """
                    INSERT INTO Embeddings (taxonID, name, promptVariant, modelID, hash, vector)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT (taxonID, name, promptVariant, modelID)
                    DO UPDATE SET
                        hash = excluded.hash,
                        vector = excluded.vector 
                    """,
                    (emb_rows)
                )
                # commit after each batch so little progress is lost in the case of a crash
                conn.commit()
                batch_num += 1
    
    print("Finished!")
        
def clean_embeddings():
    with sqlite3.connect(DB / DB_NAME) as conn:
        conn.execute(
            """
            DELETE FROM Embeddings
            WHERE taxonID IN (
                SELECT taxonID
                FROM Taxa
                WHERE includeAsChoice = 0
            );
            """
        )
        conn.commit()

# -- EXECUTION --
clean_embeddings()
update_embeddings()