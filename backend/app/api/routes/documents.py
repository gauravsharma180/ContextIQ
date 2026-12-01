from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from fastapi.responses import JSONResponse

from app.api.deps import document_service
from app.db import repository
from app.schemas.documents import DocumentListOut, DocumentOut, DocumentUploadOut
from app.services.ingestion_service import DocumentService

router = APIRouter(prefix="/documents", tags=["documents"])


# Plain `def` (not async): ingestion is CPU-bound, so FastAPI runs it in a threadpool.
@router.post(
    "",
    response_model=DocumentUploadOut,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Identical file already indexed; existing record returned"}},
)
def upload_document(file: UploadFile = File(...), svc: DocumentService = Depends(document_service)):
    doc, created = svc.upload(file.filename, file.file)
    body = DocumentUploadOut.model_validate(doc).model_copy(update={"duplicate": not created})
    if created:
        return body
    return JSONResponse(status_code=status.HTTP_200_OK, content=body.model_dump(mode="json"))


@router.get("", response_model=DocumentListOut)
def list_documents(svc: DocumentService = Depends(document_service)):
    return DocumentListOut(documents=repository.list_documents(svc.db))


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: str, svc: DocumentService = Depends(document_service)):
    return svc.get(document_id)


@router.post("/{document_id}/reindex", response_model=DocumentOut)
def reindex_document(document_id: str, svc: DocumentService = Depends(document_service)):
    return svc.reindex(document_id)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: str, svc: DocumentService = Depends(document_service)):
    svc.delete(document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
