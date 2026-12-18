"""Separate short-lived image links for profile checks and signed date agreements."""
import base64
import hashlib
import io
import os
from datetime import datetime, timezone
from flask import send_file, abort
import db
import auth_sessions
from bgv_app import Protection

def purge(conn):
 with auth_sessions.transaction(conn):
  auth_sessions.sql(conn,'UPDATE "FaceImageLease" SET protected_images=?,revoked=1 WHERE expires_at<? AND protected_images<>?',('',datetime.now(timezone.utc).isoformat(),''))

def register(app,get_db):
 @app.get('/agreement-image/<token>/<kind>')
 def agreement_face_image(token,kind):
  import agreement_face_match
  from api_contract import ApiError
  if len(token)!=64 or any(c not in '0123456789abcdef' for c in token) or kind not in ('selfie','aadhaar'):abort(404)
  conn=get_db()
  lease=db.fetch_one(conn,'FaceImageLease',id=hashlib.sha256(token.encode()).hexdigest())
  if not lease or lease['revoked'] or lease['expires_at']<=datetime.now(timezone.utc).isoformat():abort(404)
  images=Protection().open(lease['protected_images'])
  try:
   if not images.get('agreement') or not agreement_face_match.current(conn,lease['user_id'],images['agreement']):abort(404)
  except ApiError:
   abort(404)
  return serve(images[kind])

 @app.get('/sandbox/face-image/<token>/<kind>')
 def sandbox_face_image(token,kind):
  if os.getenv('SIGNZY_ENV','preproduction')!='preproduction' or len(token)!=64 or any(c not in '0123456789abcdef' for c in token) or kind not in ('selfie','aadhaar','avatar'):abort(404)
  lease=db.fetch_one(get_db(),'FaceImageLease',id=hashlib.sha256(token.encode()).hexdigest())
  if not lease or lease['revoked'] or lease['expires_at']<=datetime.now(timezone.utc).isoformat():abort(404)
  images=Protection().open(lease['protected_images'])
  if 'agreement' in images:abort(404)
  image=images.get(kind)
  if not image:abort(404)
  return serve(image)

 def serve(image):
  response=send_file(io.BytesIO(base64.b64decode(image['base64'],validate=True)),mimetype=image['mime'],max_age=0)
  response.headers['Cache-Control']='no-store, private';response.headers['X-Content-Type-Options']='nosniff';response.headers['Referrer-Policy']='no-referrer'
  return response
