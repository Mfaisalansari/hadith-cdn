import json
import os

CHUNK_SIZE = 100


def process_file(input_file, output_base_dir):
    # Extract collection name (bukhari, muslim, etc.)
    collection = os.path.basename(input_file).replace("_clean.json", "")

    print(f"\n📦 Processing: {collection}")

    with open(input_file, encoding="utf-8") as f:
        data = json.load(f)

    collection_dir = os.path.join(output_base_dir, collection)
    os.makedirs(collection_dir, exist_ok=True)

    total_chunks = 0

    for i in range(0, len(data), CHUNK_SIZE):
        chunk = data[i:i + CHUNK_SIZE]
        file_index = i // CHUNK_SIZE + 1

        file_path = os.path.join(collection_dir, f"{file_index}.json")

        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(chunk, f, ensure_ascii=False, indent=2)

        total_chunks += 1

    print(f"✅ {collection}: {total_chunks} chunks created")

    return {
        "collection": collection,
        "total_hadith": len(data),
        "chunks": total_chunks
    }


def run_all():
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    INPUT_DIR = os.path.join(BASE_DIR, "output", "clean")
    OUTPUT_DIR = os.path.join(BASE_DIR, "output", "cdn")

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    index_data = []

    for file in os.listdir(INPUT_DIR):
        if file.endswith("_clean.json"):
            input_path = os.path.join(INPUT_DIR, file)

            result = process_file(input_path, OUTPUT_DIR)
            index_data.append(result)

    # ✅ Create index.json (VERY IMPORTANT)
    index_path = os.path.join(OUTPUT_DIR, "index.json")

    with open(index_path, "w", encoding="utf-8") as f:
        json.dump({"collections": index_data}, f, indent=2)

    print("\n🌐 index.json created successfully")


if __name__ == "__main__":
    run_all()