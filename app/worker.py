from celery import Celery
from app.agents.orchestrator import run_resume_pipeline
from app.database import SessionLocal, Candidate
import os

redis_url = os.getenv("REDIS_URL", "redis://redis:6379/0")
celery = Celery(__name__, broker=redis_url, backend=redis_url)

@celery.task(name="process_resume")
def process_resume_task(file_path: str, filename: str, job_id: int = None):
    try:
        # Run the Multi-Agent orchestrator
        result = run_resume_pipeline(file_path)
        
        # Extract necessary components
        structured_info = result.get("structured_json", {})
        if "ResumeParseResult" in structured_info:
            structured_info = structured_info["ResumeParseResult"]
            
        if "errors" in result and result["errors"]:
            # Append error trace to the raw_text for debugging, but KEEP the structural fallback
            result["raw_text"] = "Parsing Errors: " + " | ".join(result["errors"]) + "\n\n" + result.get("raw_text", "")
                
        structured_info["file_path"] = file_path
        structured_info["filename"] = filename
        
        normalized_skills = result.get("normalized_skills", structured_info.get("skills", []))
        
        # Decorate the JSON with normalized info
        structured_info["normalized_skills"] = normalized_skills
        
        personal_info = structured_info.get("personal_info", {})
        if not isinstance(personal_info, dict):
             personal_info = {}
             
        # Make a better effort for unknown candidates
        name = personal_info.get("name")
        if not name: name = filename.split('.')[0]
        
        # Save parsed data to DB
        db = SessionLocal()
        candidate = Candidate(
            name=name,
            job_id=job_id,
            resume_data=structured_info,
            raw_text=result.get("raw_text", "")
        )
        db.add(candidate)
        db.commit()
        db.refresh(candidate)
        candidate_id = candidate.id
        db.close()
            
        return {
            "candidate_id": candidate_id, 
            "status": "completed", 
            "message": f"Successfully parsed {filename}"
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"status": "failed", "error": str(e)}
