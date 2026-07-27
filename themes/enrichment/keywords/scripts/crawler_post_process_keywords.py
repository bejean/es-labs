#!python
import argparse
import json
import os
import time
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))  # labs/
import config  # noqa: F401  — wires sys.path
from nlp_keywords import NlpKeywordsFactory


# --- Functions
def write_output_files(output_list, output_directory, output_count):
    """Writes data to a JSON file."""
    if len(output_list) > 0:
        output_filename = f"{output_count}.json"
        filepath = os.path.join(output_directory, output_filename)
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(output_list, f, ensure_ascii=False, indent=4)


def build_text(doc):
    title = doc.get("title", "").strip()
    if title and title[-1] not in ".!?":
        title += "."
    meta = doc.get("meta_description", "").strip()
    return f"{title} {meta}".strip()


# --- Main Processing
def main(directory_input, keywords_mode, keywords_model, score_threshold, output_csv_file, items_by_output_file):
    """Main function"""

    if output_csv_file:
        output_csv_file_path = os.path.dirname(output_csv_file)
        if not os.path.isdir(output_csv_file_path):
            print(f"Error: The folder for CSV file {output_csv_file_path} was not found.")
            return

    if not output_csv_file:
        directory_output = directory_input + '/keywords'

        # Create output directory if it doesn't exist
        if not os.path.exists(directory_output):
            try:
                os.makedirs(directory_output)
            except OSError as e:
                print(f"Failed to create output directory {directory_output}: {e}")
                return

    else:
        csv_rows = {}

    print(f"Starting Crawl post processing for keywords {directory_input}")

    # === Process files
    processed_file_count = 0
    processed_item_skipped = 0
    processed_item_output = 0

    start_time = time.time()

    # Get all JSON files in the directory
    json_files = [f for f in os.listdir(directory_input) if f.endswith('.json')]
    print(f"Found {len(json_files)} JSON files to process")

    # Build keyword extractor
    try:
        kwargs = {"model": keywords_model}
        if score_threshold is not None:
            kwargs["score_threshold"] = score_threshold
        nlp_keywords = NlpKeywordsFactory.build(keywords_mode, **kwargs)
        print(f"Loaded keywords extractor: {keywords_mode} - {keywords_model}")
    except Exception as e:
        print(f"Failed to load keywords extractor: {e}")
        return

    if not output_csv_file:
        output_list = []
        output_count = 0

    for i, filename in enumerate(json_files):
        if not filename.endswith('.json'):
            print(f"Skipping non-JSON file: {filename}")
            continue

        filepath = os.path.join(directory_input, filename)
        
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except json.JSONDecodeError as e:
            print(f"Error reading JSON file {filename}: {e}")
            continue
        except Exception as e:
            print(f"Error opening file {filename}: {e}")
            continue

        processed_file_count += 1
        
        # Process each document in the file
        for doc in data:
            try:
                # Build text from title and meta description
                text = build_text(doc)
                
                if not text.strip():
                    processed_item_skipped += 1
                    continue

                # Extract keywords
                keywords = nlp_keywords.get_keywords(text)
                
                # Add keywords to document
                doc['keywords'] = keywords
                
                if not output_csv_file:
                    # Add to output list for JSON output
                    output_list.append(doc)
                    processed_item_output += 1
                    
                    # Write output files when reaching the limit
                    if len(output_list) >= items_by_output_file:
                        write_output_files(output_list, directory_output, output_count)
                        output_list = []
                        output_count += 1
                        
                else:
                    # Handle CSV output (collect all keywords)
                    url = doc.get('url', 'unknown')
                    if keywords:
                        for keyword in keywords:
                            if keyword not in csv_rows:
                                csv_rows[keyword] = []
                            csv_rows[keyword].append(url)
                    processed_item_output += 1

            except Exception as e:
                print(f"Error processing document in {filename}: {e}")
                processed_item_skipped += 1
                continue

        # Progress indicator
        if (i + 1) % 10 == 0:
            print(f"Processed {i + 1}/{len(json_files)} files...")

    # Write remaining output files
    if not output_csv_file and output_list:
        write_output_files(output_list, directory_output, output_count)

    # Write CSV file if requested
    if output_csv_file:
        try:
            import csv
            with open(output_csv_file, 'w', newline='', encoding='utf-8') as csvfile:
                writer = csv.writer(csvfile)
                writer.writerow(['Keyword', 'Count', 'URLs'])
                
                for keyword, urls in sorted(csv_rows.items()):
                    urls_str = '; '.join(urls[:5])  # Limit to first 5 URLs
                    if len(urls) > 5:
                        urls_str += f' (and {len(urls) - 5} more)'
                    writer.writerow([keyword, len(urls), urls_str])
                    
            print(f"CSV file written: {output_csv_file}")
        except Exception as e:
            print(f"Error writing CSV file: {e}")

    end_time = time.time()
    execution_time = end_time - start_time

    print(f"Processing completed in {execution_time:.2f} seconds")
    print(f"Files processed: {processed_file_count}")
    print(f"Items processed: {processed_item_output}")
    print(f"Items skipped: {processed_item_skipped}")
    if not output_csv_file:
        print(f"Output directory: {directory_output}")
    else:
        print(f"CSV output: {output_csv_file}")


# --- Main
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Process crawled data for keyword extraction")
    
    parser.add_argument("--input", required=True, help="Input directory containing JSON files")
    parser.add_argument("--mode", required=True, choices=['keybert', 'textrank', 'spacy'], 
                        help="Keyword extraction mode")
    parser.add_argument("--model", required=True, help="Model to use for keyword extraction")
    parser.add_argument("--score_threshold", type=float, default=None, 
                        help="Minimum score threshold for keywords (optional)")
    parser.add_argument("--output_csv_file", help="Output CSV file path (optional)")
    parser.add_argument("--items_by_output_file", type=int, default=500, 
                        help="Number of items per output file (default: 500)")
    
    args = parser.parse_args()

    if not os.path.isdir(args.input):
        print(f"Error: Input directory {args.input} does not exist")
        exit(1)

    main(
        directory_input=args.input,
        keywords_mode=args.mode,
        keywords_model=args.model,
        score_threshold=args.score_threshold,
        output_csv_file=args.output_csv_file,
        items_by_output_file=args.items_by_output_file
    )