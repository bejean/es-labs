#!python
import argparse
import json
import os
import re
from datetime import datetime
#from readability import Document
#from bs4 import BeautifulSoup

FRENCH_MONTHS = {
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4,
    "mai": 5, "juin": 6, "juillet": 7, "août": 8, "aout": 8,
    "septembre": 9, "octobre": 10, "novembre": 11,
    "décembre": 12, "decembre": 12,
}

# --- Functions
def parse_french_date(date_string):
    """Parse a French literal date like '14 mars 2025' or '1er janvier 2025'.
    Returns 'YYYY-MM-DD' or None. Locale-independent."""
    match = re.search(r'(\d{1,2})(?:er)?\s+(\w+)\s+(\d{4})',
                      date_string, re.IGNORECASE)
    if not match:
        return None
    day, month_name, year = match.groups()
    month = FRENCH_MONTHS.get(month_name.lower())
    if not month:
        return None
    try:
        return datetime(int(year), month, int(day)).strftime("%Y-%m-%d")
    except ValueError:
        return None

def parse_date(date_string, default_date):
    """
    Attempts to parse a date string using multiple predefined formats.
    Args:
        date_string (str): The date string to parse.
    Returns:
        datetime.datetime or None: A datetime object if parsing is successful,
                                   otherwise None.
    """
    if date_string == '':
        return default_date

    # Step 1 : date may be inside a complex string
    # Define a list of date patterns in the order of preference
    date_patterns = [
        r'\d{2}/\d{2}/\d{4}',  # DD/MM/YYYY
        r'\d{4}/\d{2}/\d{2}',  # YYYY/MM/DD
        r'\d{4}-\d{2}-\d{2}'  # YYYY-MM-DD
    ]
    for pattern in date_patterns:
        match = re.search(pattern, date_string)
        if match:
            date_string = match.group(0)
            break  # Exit the loop once a match is found

    # Step 2 : reformat date
    formats = [
        "%Y-%m-%d",  # e.g., "2023-02-01" (YYYY-MM-DD)
        "%d/%m/%Y",  # e.g., "01/02/2023" (DD/MM/YYYY)
        "%m/%d/%Y",  # e.g., "01/02/2023" (MM/DD/YYYY)
        "%Y/%m/%d",  # e.g., "2023/01/02" (YYY/MM/DD)
        "%d %B %Y",  # e.g., "06 August 2024"
        "%B %d, %Y"  # e.g., "October 31, 2023"
    ]

    for fmt in formats:
        try:
            date_object = datetime.strptime(date_string, fmt)
            date_formatted = date_object.strftime("%Y-%m-%d")
            if date_formatted == '':
                date_formatted = default_date
            return date_formatted
        except ValueError:
            # If parsing fails with the current format, try the next one
            continue

    # Step 3 : French literal dates (e.g. "14 mars 2025") — locale-independent
    french = parse_french_date(date_string)
    if french:
        return french

    # If no format matched, return None or raise an error
    return None

def fix_publication_date (data):

    publication_date = None
    if "publication_date" in data and data["publication_date"]:
        publication_date = data["publication_date"]
    else:
        if "last_crawled_at" in data and data["last_crawled_at"]:
            publication_date = data["last_crawled_at"]

    if publication_date:
        date_formatted = parse_date(publication_date, "2000-01-01")
        return date_formatted
    else:
        return None


def get_before_patterns(text, patterns):
    for p in patterns:
        match = re.split(p, text, maxsplit=1)  # split at first number sequence
        text = match[0].strip()
    return text  # no pattern found

def get_after_patterns(text, patterns):
    for p in patterns:
        match = re.split(p, text, maxsplit=1)  # split at first number sequence
        if len(match) == 2:
            text = match[1].strip()
            return text
    return None  # no pattern found


def fix_authors(data):
    authors = data.get("author") or []
    tmp = []
    patterns = ["pour"]
    for author in authors:
        author_before = get_before_patterns(author, patterns)
        if author_before and not author_before in tmp:
            tmp.append(author_before)

    authors = tmp
    tmp = []
    patterns = ["avec"]
    for author in authors:
        author_before = get_before_patterns(author, patterns)
        if author_before and not author_before in tmp:
            tmp.append(author_before)
        author_after = get_after_patterns(author, patterns)
        if author_after and not author_after in tmp:
            tmp.append(author_after)

    authors = tmp
    return authors

# Préfixes de langue en tête de chemin d'URL (sites multilingues : /en/africa/…).
LANG_PREFIXES = {"en", "fr"}


def strip_lang_prefix(data):
    """Rubrique = url_path_dir1 (présélection de /compare, lot 7). Sur un site
    multilingue (RFI : /en/africa/…), le 1er segment est la langue : on décale les
    url_path_dirN d'un cran pour que url_path_dir1 porte la rubrique (africa)."""
    if data.get("url_path_dir1") not in LANG_PREFIXES or not data.get("url_path_dir2"):
        return
    n = 1
    while f"url_path_dir{n + 1}" in data:
        data[f"url_path_dir{n}"] = data[f"url_path_dir{n + 1}"]
        n += 1
    data.pop(f"url_path_dir{n}")
    # /en/<titre> sans rubrique : le seul segment restant est l'article, pas une rubrique
    if n == 2:
        data.pop("url_path_dir1")


def fill_from_variants(data, base):
    """If `base` is empty, fall back to the first non-empty suffixed variant
    (base_2, base_3, ...). The crawler emits these when several extraction
    rules target the same field, and may omit some suffixes (gaps possible).
    Variant keys are popped so they don't leak into the output."""
    variants = sorted(
        (int(k.rsplit("_", 1)[1]), k)
        for k in list(data)
        if re.fullmatch(rf"{re.escape(base)}_\d+", k)
    )
    for _, k in variants:
        value = data.pop(k)
        if value and not data.get(base):
            data[base] = value

def write_output_files(output_list, output_directory, output_count):
    """Writes data to a JSON file."""
    if len(output_list) > 0:
        output_filename = f"{output_count}.json"
        filepath = os.path.join(output_directory, output_filename)
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(output_list, f, ensure_ascii=False, indent=4)


# --- Main Processing
def main(directory_input, directory_output, items_by_output_file, log_file=None):
    """Main function"""

    print(f"Starting Crawl post processing {directory_input}")


    # Create output directory if it doesn't exist
    if not os.path.exists(directory_output):
        try:
            os.makedirs(directory_output)
        except OSError as e:
            print(f"Failed to create output directory {directory_output}: {e}")
            return

    # === Process files
    processed_count = 0
    processed_skipped = 0
    processed_output = 0

    output_count = 0
    output_list = []
    missing_log = []
    for filename in sorted(os.listdir(directory_input)):
        if filename.endswith(".json"):
            processed_count +=1
            filepath = os.path.join(directory_input, filename)
            with open(filepath, 'r', encoding='utf-8') as file:
                try:
                    data = json.load(file)

                    for base in ("article", "author", "publication_date"):
                        fill_from_variants(data, base)

                    if "article" in data:
                        data["body"] = data.pop("article")

                    data["publication_date"] = fix_publication_date (data)
                    data["author"] = fix_authors(data)
                    strip_lang_prefix(data)

                    # article checked last so a skipped (empty body) page still
                    # records its other missing fields before the continue
                    body_missing = not "body" in data or not data["body"]

                    if log_file:
                        missing = []
                        if not data["publication_date"]:
                            missing.append("publication_date")
                        if not data["author"]:
                            missing.append("author")
                        if body_missing:
                            missing.append("article")
                        if missing:
                            missing_log.append(f"{data.get('url', '')} - missing: {', '.join(missing)}")

                    if body_missing:
                        processed_skipped += 1
                        continue

                    if "full_html" in data and data["full_html"]:
                        #full_html = data.pop("full_html")
                        # https://github.com/buriy/python-readability
                        #doc = Document(full_html)
                        #t = doc.title()
                        #soup = BeautifulSoup(doc.content(), 'html.parser')
                        #text = soup.get_text()
                        data.pop("full_html")

                    output_list.append(data)
                    processed_output +=1

                    if len(output_list) >= items_by_output_file:
                        output_count += 1
                        write_output_files(output_list, directory_output, output_count)
                        output_list = []

                except json.JSONDecodeError as e:
                    print(f"Error parsing {filename}: {e}")
                except Exception as e:
                    print(f"Error processing {filename}: {e}")

    if len(output_list) > 0:
        write_output_files(output_list, directory_output, output_count + 1)

    if log_file:
        with open(log_file, 'w', encoding='utf-8') as f:
            for line in missing_log:
                f.write(line + "\n")
        print(f"Logged {len(missing_log)} pages with missing fields to {log_file}")

    print(f"Terminating Crawl post processing (Processed : {processed_count} - Accepted : {processed_output} - Skipped : {processed_skipped})")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Crawler post process script.")
    parser.add_argument("-i", "--input", required=True, type=str, help="Input directory")
    parser.add_argument("-o", "--output_directory", required=True, type=str, help="Output directory")
    parser.add_argument("-l", "--log", type=str, default=None,
        help="Log file for pages with empty publication_date, author or article")
    args = parser.parse_args()
    directory_input = args.input
    directory_output = args.output_directory
    log_file = args.log

    ITEMS_BY_OUTPUT_FILE = 10
    main(directory_input, directory_output, ITEMS_BY_OUTPUT_FILE, log_file)
