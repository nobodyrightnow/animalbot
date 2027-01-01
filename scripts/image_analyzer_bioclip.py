import torch # make sure to have a cuda version of torch
import open_clip
from PIL import Image
from io import BytesIO
import sqlite3
from config import article, DB, DB_NAME, PROMPT_VARIANT, MODEL_ID
import hashlib
import numpy as np

def load_model():
    print("Setting up model...")
    
    # Set up BioCLIP model
    model, _, preprocess = open_clip.create_model_and_transforms("hf-hub:imageomics/bioclip") # ignore training pipeline, get model and image preprocessor
    tokenizer = open_clip.get_tokenizer("hf-hub:imageomics/bioclip") # open the tokenizer to convert species data from text to tokens
    model.eval() # put the model into evaluation mode -- not training

    print("Done!")
    
    # Point model towards GPU
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = model.to(device)

    return model, preprocess, tokenizer, device

def get_image_features(image_bytes, model, preprocess, device):
    print("Preprocessing image...")

    # load image from memory
    image = Image.open(BytesIO(image_bytes)).convert("RGB")
    # load image
    image = preprocess( # adjust a PIL.Image object to fit what BioCLIP expects
        image # open the image as a PIL.Image object
    ).unsqueeze(0) # add a batch size dimension to the front of the tensor --
    # neural networks are designed to work with batches, so the model needs to be told how many images to expect

    print("Generating image embeddings...")

    # generate image embeddings
    with torch.no_grad():
        image_features = model.encode_image(image.to(device)) # convert image to embeddings on GPU
        image_features /= image_features.norm(dim=-1, keepdim=True) # normalize image for the same reason as earlier

    print("Done!")

    image_features = image_features.cpu() # send image features back to RAM to free up GPU memory

    return image_features


def get_database_features(device):
    with sqlite3.connect(DB / DB_NAME) as conn:
        rows = conn.execute(
            """
            WITH RankedNames AS (
                SELECT *,
                ROW_NUMBER() OVER (
                    PARTITION BY taxonID
                    ORDER BY rowid
                ) AS rn
                FROM Vernacular
            )
            
            SELECT t.scientificName, RankedNames.name, e.vector
            FROM Taxa t
            LEFT JOIN RankedNames
                ON t.taxonID = RankedNames.taxonID
                AND RankedNames.rn = 1
            LEFT JOIN Embeddings e
                ON t.taxonID = e.taxonID
            WHERE t.includeAsChoice = 1
            AND e.modelID = ?
            AND e.promptVariant = ?
            """,
            (MODEL_ID, PROMPT_VARIANT)
        ).fetchall()
        
        taxa = []
        embeddings = []
        
        for sName, cName, emb in rows:
            taxa.append({
                "commonName": cName,
                "scientificName": sName
            })
        
            vector = np.frombuffer(emb, dtype=np.float32).copy()
            embeddings.append(vector)
    
    text_features = torch.tensor(
        np.array(embeddings),
        dtype=torch.float32
    )
    
    # Normalise embeddings
    text_features /= text_features.norm(dim=-1, keepdim=True)
    
    return text_features.to(device), taxa


def compare_features(image_features, text_features, device):
    # Send image features and text features to GPU to perform comparison
    image_features = image_features.to(device)

    print("Comparing embeddings...")

    # Compare image embeddings vs text embeddings with matrix multiplication (@ = torch.matmul())
    similarities = image_features @ text_features.T # inner dimensions must match for matmul, so text features must be transposed

    # Flatten similarities to its singular row (it only has one because it only processes one image)
    similarities = similarities[0]

    print("Done!")

    return similarities

def print_results(similarities, taxa):
    # Convert similarity scores into probabilities (match percentage? idrk)
    probs = (similarities * 100).softmax(dim=0)

    k=5
    # Get the top k probabilities
    top_k = torch.topk(probs, k=min(k, len(taxa)))

    possibilities = ""

    # build list of possibilities from top 5 guesses
    num = 0
    for prob, i in zip(top_k.values, top_k.indices):
        num += 1
        taxon = taxa[i.item()]
        if (taxon['commonName']):
            possibilities += f"{num}. {taxon['commonName']} ({taxon['scientificName']}): {prob.item() * 100:2f}%\n"
        elif (taxon['scientificName']):
            possibilities += f"{num}. {taxon['scientificName']}: {prob.item() * 100:.2f}%\n"


    # build main conclusion from top choice
    message = ""
    best = top_k.indices[0].item()
    top_choice = taxa[best]
    if (top_choice['commonName']):
        message += f"I think it's {article(top_choice['commonName'])} ({top_choice['scientificName']})!"
    elif (top_choice['scientificName']):
        message += f"I think it's {article(top_choice['scientificName'])} specimen!"

    # return the message
    return f"{message}\n\n||{possibilities}||"



def analyze_image(image, model, preprocess, device, text_features, taxa):
    image_features = get_image_features(image, model, preprocess, device)

    similarities = compare_features(image_features, text_features, device)

    return print_results(similarities, taxa)
