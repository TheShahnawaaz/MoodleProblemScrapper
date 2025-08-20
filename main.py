import os
import re
import time
import pytesseract
from PIL import Image
import io
from playwright.sync_api import sync_playwright, expect

# --- Configuration ---
USERNAME = "your_username"
PASSWORD = "your_password"
DOWNLOAD_DIRECTORY = "Moodle_Assignments_Playwright"


MOODLE_URL = "https://moodlecse.iitkgp.ac.in/moodle/login/index.php"

# --- Submission URLs Configuration ---
# Add all the submission URLs you want to process:
# Each URL can be from different quizzes, pages, or filters
# If there are multiple pages, you can add more URLs with different page numbers
SUBMISSION_URLS = [
    # "https://moodlecse.iitkgp.ac.in/moodle/mod/quiz/report.php?id=1470&mode=overview",
    "https://moodlecse.iitkgp.ac.in/moodle/mod/quiz/report.php?id=1470&mode=overview&attempts=enrolled_with&onlygraded&onlyregraded&slotmarks=1&page=1",
    # Add more URLs as needed:
    # "https://moodlecse.iitkgp.ac.in/moodle/mod/quiz/report.php?id=1509&mode=overview",
    # "https://moodlecse.iitkgp.ac.in/moodle/mod/quiz/report.php?id=1470&mode=overview&page=2",
]

# --- Question Configuration ---
# Specify which questions to process:
# - All questions: QUESTIONS_TO_PROCESS = "all"
# - Specific questions: QUESTIONS_TO_PROCESS = [1, 2]  # Process Q.1 and Q.2 only
# - Single question: QUESTIONS_TO_PROCESS = [1]  # Process only Q.1
QUESTIONS_TO_PROCESS = "all"  # Change this to control which questions to process

if not os.path.exists(DOWNLOAD_DIRECTORY):
    os.makedirs(DOWNLOAD_DIRECTORY)


def analyze_question_columns(page):
    """
    Analyze table headers to map question numbers to column indices
    Returns a dictionary: {question_number: column_index}
    """
    question_columns = {}
    try:
        attempts_table = page.locator("#attempts")
        table_headers = attempts_table.locator("thead th").all()

        for i, header in enumerate(table_headers):
            try:
                header_text = header.inner_text().strip()
                # Look for question headers like "Q. 1", "Q. 2", etc.
                if "Q." in header_text:
                    # Extract question number
                    match = re.search(r'Q\.\s*(\d+)', header_text)
                    if match:
                        question_num = int(match.group(1))
                        question_columns[question_num] = i
                        print(f"  Mapped Q.{question_num} to column {i}")
            except Exception as e:
                continue

    except Exception as e:
        print(f"Error analyzing question columns: {e}")

    return question_columns


def get_questions_to_process(available_questions):
    """
    Determine which questions to process based on configuration
    """
    if QUESTIONS_TO_PROCESS == "all":
        return sorted(available_questions.keys())
    else:
        # Filter to only include available questions
        return [q for q in QUESTIONS_TO_PROCESS if q in available_questions]


def solve_captcha(page):
    """
    Solve CAPTCHA using pytesseract OCR
    Returns the extracted text from the CAPTCHA image
    """
    try:
        # Take a screenshot of the CAPTCHA image
        captcha_element = page.locator("#captcha-image")
        captcha_screenshot = captcha_element.screenshot()

        # Convert screenshot to PIL Image
        image = Image.open(io.BytesIO(captcha_screenshot))

        # Use pytesseract to extract text
        captcha_text = pytesseract.image_to_string(
            image, config='--psm 8 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789').strip()

        print(f"OCR extracted CAPTCHA text: '{captcha_text}'")
        return captcha_text
    except Exception as e:
        print(f"Error solving CAPTCHA with OCR: {e}")
        return None


def run(playwright):
    # Use headless=False to see the browser
    browser = playwright.chromium.launch(headless=False)
    context = browser.new_context()
    page = context.new_page()

    # --- 1. Login ---
    page.goto(MOODLE_URL)
    page.get_by_label("Username").fill(USERNAME)
    page.get_by_label("Password").fill(PASSWORD)

    # --- The CAPTCHA Challenge ---
    print("Attempting to solve CAPTCHA automatically...")

    login_successful = False
    max_retries = 3

    for attempt in range(max_retries):
        print(f"CAPTCHA attempt {attempt + 1}/{max_retries}...")

        # Try to solve CAPTCHA using OCR
        captcha_text = solve_captcha(page)

        if captcha_text:
            # Fill the CAPTCHA input field
            captcha_input = page.locator("input[name='captcha']")
            captcha_input.fill(captcha_text)

            # Click the login button
            login_button = page.get_by_role("button", name="Log in")
            login_button.click()

            try:
                # Wait for successful login (dashboard page)
                page.wait_for_url("**/moodle/", timeout=2000)
                print(f"Login successful with OCR on attempt {attempt + 1}!")
                login_successful = True
                break
            except:
                print(f"OCR CAPTCHA solution failed on attempt {attempt + 1}.")
                if attempt < max_retries - 1:
                    print("Retrying...")
                    # Go back to login page for retry
                    page.goto(MOODLE_URL)
                    page.get_by_label("Username").fill(USERNAME)
                    page.get_by_label("Password").fill(PASSWORD)
                    time.sleep(1)  # Brief pause before retry
        else:
            print(f"Could not extract CAPTCHA text on attempt {attempt + 1}.")
            if attempt < max_retries - 1:
                print("Retrying...")
                # Refresh the page to get a new CAPTCHA
                page.reload()
                page.get_by_label("Username").fill(USERNAME)
                page.get_by_label("Password").fill(PASSWORD)
                time.sleep(1)  # Brief pause before retry

    # If all OCR attempts failed, fall back to manual solving
    if not login_successful:
        print("All OCR attempts failed. Please solve CAPTCHA manually.")
        page.wait_for_url("**/moodle/", timeout=300000)
        print("Login successful!")

    # --- 3. Process Submission URLs ---
    print(f"Processing {len(SUBMISSION_URLS)} submission URLs...")

    if not SUBMISSION_URLS:
        print("No submission URLs configured! Check SUBMISSION_URLS configuration.")
        return

    total_students_processed = 0

    # Process each submission URL
    for url_index, submission_url in enumerate(SUBMISSION_URLS, 1):
        print(
            f"\n--- Processing Submission URL {url_index}/{len(SUBMISSION_URLS)} ---")
        print(f"URL: {submission_url}")

        # Navigate to the submission URL
        try:
            page.goto(submission_url)
            print(f"Successfully navigated to submission URL {url_index}")
        except Exception as e:
            print(f"Error navigating to URL {url_index}: {e}")
            continue

        # Locate the table with id attempts
        attempts_table = page.locator("#attempts")
        print(attempts_table)

        # --- Analyze Question Columns ---
        print("\n=== QUESTION COLUMN MAPPING ===")
        question_columns = analyze_question_columns(page)
        questions_to_process = get_questions_to_process(question_columns)

        print(f"Available questions: {sorted(question_columns.keys())}")
        print(f"Questions to process: {questions_to_process}")
        print("=== END QUESTION MAPPING ===\n")

        # Locate all the rows in the table body
        student_rows = attempts_table.locator("tbody tr")

        # Get the count to iterate properly
        row_count = student_rows.count()
        print(f"Found {row_count} student submissions at URL {url_index}.")

        if not questions_to_process:
            print("No questions to process. Skipping URL.")
            continue

        # Process each student at this URL
        for i in range(row_count):
            row = student_rows.nth(i)

            # --- Extract Roll Number by its column position ---
            # Column 4 is the username (roll number) based on table analysis
            roll_number_cell = row.locator("td").nth(3)
            roll_number = roll_number_cell.inner_text().strip()

            if not roll_number:
                print("Skipping a row, could not find roll number.")
                continue

            print(f"Processing student: {roll_number}")
            total_students_processed += 1

            # Process each selected question for this student
            for question_num in questions_to_process:
                if question_num not in question_columns:
                    print(
                        f"  Question {question_num} not found in table. Skipping.")
                    continue

                column_index = question_columns[question_num]
                print(
                    f"\n  Processing Question {question_num} (column {column_index})...")

                # Get the cell for this question
                question_cell = row.locator("td").nth(column_index)

                # Look for any clickable link in this cell (handles both "Requires grading" and marks)
                try:
                    question_link = question_cell.locator("a").first

                    # Check if link exists
                    if question_link.count() == 0:
                        print(
                            f"    No clickable link found for Question {question_num}")
                        continue

                    # Get link text for debugging
                    link_text = question_link.inner_text().strip()
                    print(f"    Found link: '{link_text}'")

                    # --- Click on the question link ---
                    print(f"    Clicking on Question {question_num} link...")

                    # Handle potential new window/tab opening
                    with context.expect_page() as new_page_info:
                        question_link.click()

                    # Check if a new page opened
                    try:
                        new_page = new_page_info.value
                        print(f"    New page opened: {new_page.url}")
                        # Switch to the new page
                        current_page = new_page
                    except:
                        # No new page opened, continue with current page
                        print("    No new page opened, staying on current page")
                        current_page = page

                    # Wait a moment for the page to load
                    time.sleep(1)

                    # Create the student's folder (needed for both text and file downloads)
                    student_folder_path = os.path.join(
                        DOWNLOAD_DIRECTORY, roll_number)
                    if not os.path.exists(student_folder_path):
                        os.makedirs(student_folder_path)

                    # Extract text answer from the textbox
                    print(
                        f"    Extracting text answer for Q.{question_num}...")
                    try:
                        textbox = current_page.locator(
                            "div[role='textbox']").first
                        text_content = textbox.inner_text(timeout=5000)

                        if text_content.strip():
                            # Save text answer to file with question number
                            text_file_path = os.path.join(
                                student_folder_path, f"{roll_number}_Q{question_num}_answer.txt")
                            with open(text_file_path, 'w', encoding='utf-8') as f:
                                f.write(text_content.strip())
                            print(
                                f"    -> Saved text answer to '{roll_number}_Q{question_num}_answer.txt'")
                        else:
                            print(
                                f"    -> No text answer found for Q.{question_num} (empty textbox)")

                    except Exception as e:
                        print(
                            f"    -> No text answer found for Q.{question_num}: {e}")

                    # Look for downloadable files for this question
                    print(
                        f"    Looking for downloadable files for Q.{question_num}...")

                    # Find download link using Moodle URL patterns (5 second timeout)
                    try:
                        submission_link = current_page.locator(
                            "a[href*='forcedownload=1'], a[href*='pluginfile.php'], a[href*='response_attachments']").first

                        # Wait for the link to be available (5 second timeout)
                        submission_link.wait_for(timeout=5000)

                        # Download the file (5 second timeout)
                        with current_page.expect_download(timeout=5000) as download_info:
                            submission_link.click()

                        download = download_info.value

                        # Save the file with question number in the name
                        original_filename = download.suggested_filename
                        name_parts = original_filename.rsplit('.', 1)
                        if len(name_parts) == 2:
                            new_filename = f"{name_parts[0]}_Q{question_num}.{name_parts[1]}"
                        else:
                            new_filename = f"{original_filename}_Q{question_num}"

                        file_path = os.path.join(
                            student_folder_path, new_filename)
                        download.save_as(file_path)

                        print(
                            f"    -> Downloaded '{new_filename}' for Q.{question_num}")

                    except Exception as e:
                        print(
                            f"    -> No downloadable file found for Q.{question_num}: {e}")

                    # Go back to the list for the next question
                    if current_page != page:
                        # Close the new page and go back to original page
                        current_page.close()
                        print(
                            f"    Closed Q.{question_num} page, back to student list")
                    else:
                        # Same page, just go back
                        page.go_back()

                    time.sleep(1)  # Be nice to the server

                except Exception as e:
                    print(f"    Error processing Question {question_num}: {e}")
                    continue

        print(f"Completed URL {url_index} - processed {row_count} students")

    print(f"\n--- Automation Complete ---")
    print(f"Total students processed: {total_students_processed}")
    print(f"URLs processed: {len(SUBMISSION_URLS)}")

    context.close()
    browser.close()


with sync_playwright() as playwright:
    run(playwright)
