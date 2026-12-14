import os
try:
    import fitz # PyMuPDF
except ImportError:
    fitz = None
from ..core.logger import setup_logger

logger = setup_logger("PDFSkill")

class PDFSkill:
    """
    Advanced PDF Editing Skill.
    Supports:
    - Merging multiple PDFs
    - Splitting a PDF into pages
    - Extracting text from a PDF
    - Replacing text (experimental)
    """
    def __init__(self, brain=None):
        self.brain = brain

    def handle_action(self, data):
        """
        Executes the PDF action dispatched from the orchestrator.
        """
        sub_action = data.get("sub_action")
        source = data.get("source")
        output_name = data.get("output_name")
        
        # Build extras dictionary containing other possible parameters
        extras = {}
        for key in ["pages", "search", "replace", "content"]:
            if key in data:
                extras[key] = data[key]
                
        return self.run(sub_action, source, output_name, extras)

    def run(self, action_type, source, output_name=None, extras=None):
        """
        Executes the PDF operation based on the action_type.
        """
        if fitz is None:
            return "Error: PyMuPDF (fitz) is not installed."
        extras = extras or {}
        try:
            if action_type == "merge":
                return self.merge(source, output_name)
            elif action_type == "split":
                return self.split(source, extras.get("pages"), output_name)
            elif action_type == "extract_text":
                return self.extract_text(source)
            elif action_type == "replace_text":
                return self.replace_text(source, extras.get("search"), extras.get("replace"), output_name)
            elif action_type == "create":
                return self.create_pdf(extras.get("content", ""), output_name)
            else:
                return f"Unknown PDF operation: {action_type}"
        except Exception as e:
            logger.error(f"PDF operation failed: {e}")
            return f"PDF operation failed: {e}"

    def merge(self, source_paths, output_name):
        """Merges multiple PDF files into one."""
        if fitz is None:
            return "Error: PyMuPDF (fitz) is not installed."
        if not source_paths:
            return "Error: No source PDF files provided for merging."
        if isinstance(source_paths, str):
            source_paths = [p.strip() for p in source_paths.split(",") if p.strip()]

        valid_paths = [p for p in source_paths if os.path.exists(p)]
        if not valid_paths:
            return "Error: No valid PDF files found for merging."

        if not output_name:
            output_name = "merged_document.pdf"

        if not output_name.lower().endswith(".pdf"):
            output_name += ".pdf"

        output_path = os.path.join(os.path.dirname(valid_paths[0]), output_name)
        
        doc_out = fitz.open()
        for path in valid_paths:
            try:
                doc_in = fitz.open(path)
                doc_out.insert_pdf(doc_in)
                doc_in.close()
            except Exception as e:
                logger.warning(f"Skipping {path}: {e}")

        doc_out.save(output_path)
        doc_out.close()
        return f"Successfully merged {len(valid_paths)} files into: {output_path}"

    def split(self, source_path, pages, output_name):
        """Splits specific pages from a PDF into a new file."""
        if fitz is None:
            return "Error: PyMuPDF (fitz) is not installed."
        if not source_path or not os.path.exists(source_path):
            return f"Error: File not found: {source_path}"

        if not pages:
            return "Error: No pages specified for splitting (e.g., '1,2,5' or '1-5')."

        if not output_name:
            base = os.path.splitext(os.path.basename(source_path))[0]
            output_name = f"{base}_split.pdf"

        output_path = os.path.join(os.path.dirname(source_path), output_name)
        
        doc_in = fitz.open(source_path)
        doc_out = fitz.open()

        # Parse page strings (1-indexed for users, 0-indexed for fitz)
        try:
            if "-" in str(pages):
                start, end = map(int, pages.split("-"))
                doc_out.insert_pdf(doc_in, from_page=start-1, to_page=end-1)
            else:
                p_list = [int(p.strip()) - 1 for p in str(pages).split(",")]
                for p in p_list:
                    if 0 <= p < len(doc_in):
                        doc_out.insert_pdf(doc_in, from_page=p, to_page=p)
        except Exception as e:
            return f"Error parsing pages '{pages}': {e}"

        doc_out.save(output_path)
        doc_in.close()
        doc_out.close()
        return f"Successfully split pages {pages} into: {output_path}"

    def extract_text(self, source_path):
        """Extracts all text from a PDF."""
        if fitz is None:
            return "Error: PyMuPDF (fitz) is not installed."
        if not source_path or not os.path.exists(source_path):
            return f"Error: File not found: {source_path}"

        doc = fitz.open(source_path)
        text = ""
        for page in doc:
            text += page.get_text()
        doc.close()
        
        if not text.strip():
            return "No text could be extracted (the PDF might be image-based/scanned)."
        return text

    def replace_text(self, source_path, search_text, replace_text, output_name):
        """[EXPERIMENTAL] Redacts search_text and overlays replace_text."""
        if fitz is None:
            return "Error: PyMuPDF (fitz) is not installed."
        if not source_path or not os.path.exists(source_path):
            return f"Error: File not found: {source_path}"

        if not search_text or not replace_text:
            return "Error: Missing search or replacement text."

        if not output_name:
            base = os.path.splitext(os.path.basename(source_path))[0]
            output_name = f"{base}_edited.pdf"

        output_path = os.path.join(os.path.dirname(source_path), output_name)
        
        doc = fitz.open(source_path)
        count = 0
        
        for page in doc:
            areas = page.search_for(search_text)
            if not areas:
                continue
            # 1. Redact all matches on this page before inserting replacement text
            for rect in areas:
                page.add_redact_annot(rect, fill=(1, 1, 1))
            page.apply_redactions()
            # 2. Overlay new text
            for rect in areas:
                page.insert_text(rect.bl - (0, 2), replace_text, fontsize=11, color=(0, 0, 0))
                count += 1

        doc.save(output_path)
        doc.close()
        return f"Successfully replaced '{search_text}' with '{replace_text}' in {count} locations. Saved to: {output_path}"

    def create_pdf(self, content, output_name):
        """Creates a new PDF from text content."""
        if not content:
            return "Error: No content provided for PDF creation."

        if not output_name:
            output_name = "generated_document.pdf"

        if not output_name.lower().endswith(".pdf"):
            output_name += ".pdf"

        output_path = os.path.join(os.getcwd(), output_name)

        try:
            from fpdf import FPDF
            pdf = FPDF()
            pdf.add_page()
            # FPDF2 supports 'helvetica' by default (Arial is an alias)
            pdf.set_font("helvetica", size=12)
            
            # Multi-cell handles automatic line breaks
            safe_text = content.encode('latin-1', 'replace').decode('latin-1')
            try:
                pdf.multi_cell(0, 10, text=safe_text)
            except TypeError:
                pdf.multi_cell(0, 10, txt=safe_text)
            
            pdf.output(output_path)
            return f"Successfully created PDF: {output_path}"
        except Exception as e:
            logger.error(f"Failed to create PDF: {e}")
            return f"Error creating PDF: {e}"
