/**
 * Ajapaik Rephoto Background Uploader
 * Uses IndexedDB to store photo uploads locally and runs them in the background
 */

// Minimal i18n helper for legacy JS environment
// Prefer existing Django-provided gettext if available; otherwise, return the source string.
const _t = (typeof window !== 'undefined' && typeof window.gettext === 'function') ? window.gettext : (s) => s;

class AjpDb {
    dbName = 'AjpRephotoUploads';
    storeName = 'uploads';
    version = 1;
    db = null;

    open() {
        return new Promise((resolve, reject) => {
            if (this.db) return resolve(this.db);

            const request = indexedDB.open(this.dbName, this.version);
            request.onerror = () => reject(request.error);
            request.onsuccess = () => {
                this.db = request.result;
                resolve(this.db);
            };
            request.onupgradeneeded = (e) => {
                const db = e.target.result;
                if (!db.objectStoreNames.contains(this.storeName)) {
                    db.createObjectStore(this.storeName, { keyPath: 'id', autoIncrement: true });
                }
            };
        });
    }

    async getUploads() {
        const db = await this.open();
        return new Promise((resolve, reject) => {
            const transaction = db.transaction(this.storeName, 'readonly');
            const store = transaction.objectStore(this.storeName);
            const request = store.getAll();
            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
        });
    }

    async addUpload(upload) {
        const db = await this.open();
        return new Promise((resolve, reject) => {
            const transaction = db.transaction(this.storeName, 'readwrite');
            const store = transaction.objectStore(this.storeName);
            const request = store.add(upload);
            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
        });
    }

    async updateUpload(upload) {
        const db = await this.open();
        return new Promise((resolve, reject) => {
            const transaction = db.transaction(this.storeName, 'readwrite');
            const store = transaction.objectStore(this.storeName);
            const request = store.put(upload);
            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
        });
    }

    async deleteUpload(id) {
        const db = await this.open();
        return new Promise((resolve, reject) => {
            const transaction = db.transaction(this.storeName, 'readwrite');
            const store = transaction.objectStore(this.storeName);
            const request = store.delete(id);
            request.onsuccess = () => resolve();
            request.onerror = () => reject(request.error);
        });
    }
}

const AjpRephotoUploader = {
    db: new AjpDb(),
    currentXhr: null,
    currentUpload: null,
    retryTimer: null,
    isProcessing: false,

    init() {
        if (window.location.pathname.includes('/capture/')) {
            return;
        }
        this.injectStyles();
        this.processQueue();

        // Listen for network connection restoration
        window.addEventListener('online', () => {
            this.processQueue();
        });
    },

    injectStyles() {
        if (document.getElementById('ajp-upload-styles')) return;
        const style = document.createElement('style');
        style.id = 'ajp-upload-styles';
        style.innerHTML = `
      .ajp-upload-widget {
        position: fixed;
        bottom: 20px;
        right: 20px;
        width: 320px;
        background: rgba(34, 34, 34, 0.95);
        backdrop-filter: blur(8px);
        -webkit-backdrop-filter: blur(8px);
        border: 1px solid rgba(255, 255, 255, 0.15);
        border-radius: 10px;
        box-shadow: 0 4px 24px rgba(0,0,0,0.6);
        color: #fff;
        padding: 14px 16px;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        z-index: 100000;
        display: flex;
        flex-direction: column;
        gap: 8px;
        transition: opacity 0.3s ease, transform 0.3s ease;
      }
      .ajp-upload-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-size: 13px;
        font-weight: 600;
      }
      .ajp-upload-title {
        display: flex;
        align-items: center;
        gap: 6px;
      }
      .ajp-upload-status {
        font-size: 11px;
        color: #aaa;
      }
      .ajp-upload-progress-container {
        width: 100%;
        background: rgba(255, 255, 255, 0.1);
        height: 6px;
        border-radius: 3px;
        overflow: hidden;
      }
      .ajp-upload-progress-bar {
        height: 100%;
        background: #fca311;
        width: 0%;
        transition: width 0.1s ease;
      }
      .ajp-upload-actions {
        display: flex;
        justify-content: flex-end;
        gap: 8px;
        margin-top: 4px;
        flex-wrap: wrap;
      }
      .ajp-upload-btn {
        background: rgba(255,255,255,0.08);
        border: 1px solid rgba(255,255,255,0.15);
        color: #fff;
        padding: 5px 12px;
        border-radius: 15px;
        font-size: 11px;
        cursor: pointer;
        text-decoration: none;
        font-weight: 600;
        display: inline-flex;
        align-items: center;
        transition: background 0.2s;
      }
      .ajp-upload-btn:hover {
        background: rgba(255,255,255,0.18);
        text-decoration: none;
        color: #fff;
      }
      .ajp-upload-btn-primary {
        background: #fca311;
        border-color: #fca311;
        color: #000;
      }
      .ajp-upload-btn-primary:hover {
        background: #e5920f;
        color: #000;
      }
    `;
        document.head.appendChild(style);
    },

    async injectJpegComment(blob, commentString) {
        try {
            const arrayBuffer = await blob.arrayBuffer();
            const view = new DataView(arrayBuffer);

            if (arrayBuffer.byteLength < 4 || view.getUint16(0) !== 0xFFD8) {
                console.warn('Not a valid JPEG blob, skipping metadata injection');
                return blob;
            }

            const commentBytes = new TextEncoder().encode(commentString);
            const commentLength = commentBytes.length + 2;

            const marker = new Uint8Array(4 + commentBytes.length);
            marker[0] = 0xFF;
            marker[1] = 0xFE;
            marker[2] = (commentLength >> 8) & 0xFF;
            marker[3] = commentLength & 0xFF;
            marker.set(commentBytes, 4);

            const original = new Uint8Array(arrayBuffer);
            return new Blob([original.subarray(0, 2), marker, original.subarray(2)], { type: 'image/jpeg' });
        } catch (e) {
            console.error('Failed to inject JPEG comment:', e);
            return blob;
        }
    },

    async downloadUpload(uploadId) {
        try {
            const uploads = await this.db.getUploads();
            const upload = uploads.find(u => u.id === uploadId);
            if (!upload) {
                alert(_t('Upload not found'));
                return;
            }

            const url = URL.createObjectURL(upload.croppedBlob);
            const a = document.createElement('a');
            a.href = url;

            const authorId = upload.authorId || 'unknown';
            const scaleText = `scale-${upload.scaleFactor.toFixed(3)}`;
            a.download = `Ajapaik-rephotography-${authorId}-${upload.photoId}-${scaleText}.jpg`;

            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(url);
        } catch (e) {
            console.error('Failed to download upload:', e);
            alert(_t('Download failed'));
        }
    },

    async enqueue(data) {
        const authorId = data.authorId || 'anon';
        const photoId = data.photoId;
        const photoSlug = data.photoSlug;
        const fullBlob = data.fullBlob;
        const croppedBlob = data.croppedBlob;
        const scaleFactor = data.scaleFactor;
        const uploadUrl = data.uploadUrl;
        const redirectUrl = data.redirectUrl;
        const lat = data.lat;
        const lon = data.lon;
        const yaw = data.yaw;
        const pitch = data.pitch;
        const roll = data.roll;
        const accuracy = data.accuracy ?? null;
        const flip = data.flip ?? null;

        try {
            const existingUploads = await this.db.getUploads();
            const recentDuplicate = existingUploads.find(u =>
                u.photoId === photoId &&
                (u.status === 'pending' || u.status === 'uploading') &&
                (Date.now() - u.createdAt < 60000)
            );
            if (recentDuplicate) {
                console.log('Skipping duplicate enqueue, upload already in progress');
                window.location.replace(redirectUrl);
                return;
            }
        } catch (e) {
            console.warn('Failed to check existing uploads before enqueueing:', e);
        }

        let randomSuffix;
        if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
            randomSuffix = crypto.randomUUID().replaceAll('-', '').substring(0, 8);
        } else if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
            const randArr = new Uint32Array(1);
            crypto.getRandomValues(randArr);
            randomSuffix = randArr[0].toString(36);
        } else {
            randomSuffix = Date.now().toString(36);
        }

        const uploadId = `${Date.now()}_${authorId}_${photoId}_${randomSuffix}`;
        const upload = {
            uploadId,
            authorId,
            photoId,
            photoSlug,
            fullBlob,
            croppedBlob,
            scaleFactor,
            uploadUrl,
            redirectUrl,
            lat,
            lon,
            yaw,
            pitch,
            roll,
            accuracy,
            flip,
            status: 'pending',
            progress: 0,
            error: null,
            createdAt: Date.now(),
        };
        await this.db.addUpload(upload);

        // Redirect immediately to prevent user blocking
        window.location.replace(redirectUrl);
    },

    async processQueue() {
        if (this.isProcessing) return;
        this.isProcessing = true;

        try {
            const uploads = await this.db.getUploads();

            // Sort oldest first
            uploads.sort((a, b) => a.createdAt - b.createdAt);

            const activeUpload = uploads.find(u => u.status === 'uploading' || u.status === 'pending' || u.status === 'failed');

            if (!activeUpload) {
                this.hideWidget();
                this.isProcessing = false;
                return;
            }

            this.currentUpload = activeUpload;
            this.showWidget(activeUpload);

            if (activeUpload.status === 'failed') {
                // Wait and retry automatically if failed, unless offline
                if (!navigator.onLine) {
                    this.updateWidgetStatus(activeUpload, _t('No network connection (waiting for connectivity)'));
                    this.isProcessing = false;
                    return;
                }

                this.updateWidgetStatus(activeUpload, _t('Retrying...'));
                await new Promise(resolve => setTimeout(resolve, 3000));
            }

            this.startUpload(activeUpload);
        } catch (err) {
            console.error('Error processing upload queue:', err);
            this.isProcessing = false;
        }
    },

    startUpload(upload) {
        upload.status = 'uploading';
        this.db.updateUpload(upload);
        this.updateWidgetProgress(0);
        this.updateWidgetStatus(upload, _t('Uploading...'));

        const xhr = new XMLHttpRequest();
        this.currentXhr = xhr;

        const formData = new FormData();
        formData.append('client_upload_id', upload.uploadId || `${upload.createdAt}_${upload.authorId}_${upload.photoId}`);
        formData.append('user_file[]', upload.fullBlob, 'rephoto.jpg');
        formData.append('cropped_file', upload.croppedBlob, 'rephoto_cropped.jpg');
        formData.append('scale_factor', upload.scaleFactor);
        if (upload.lat !== null && upload.lat !== undefined) {
            formData.append('lat', upload.lat);
        }
        if (upload.lon !== null && upload.lon !== undefined) {
            formData.append('lon', upload.lon);
        }
        if (upload.yaw !== null && upload.yaw !== undefined) {
            formData.append('yaw', upload.yaw);
        }
        if (upload.pitch !== null && upload.pitch !== undefined) {
            formData.append('pitch', upload.pitch);
        }
        if (upload.roll !== null && upload.roll !== undefined) {
            formData.append('roll', upload.roll);
        }
        if (upload.accuracy !== null && upload.accuracy !== undefined) {
            formData.append('accuracy', upload.accuracy);
        }
        if (upload.flip !== null && upload.flip !== undefined) {
            formData.append('flip', upload.flip ? '1' : '0');
        }

        xhr.open('POST', upload.uploadUrl, true);
        xhr.withCredentials = true; // Send session cookies

        xhr.upload.addEventListener('progress', (e) => {
            if (e.lengthComputable) {
                const percent = Math.round((e.loaded / e.total) * 100);
                upload.progress = percent;
                this.updateWidgetProgress(percent);
            }
        });

        xhr.onload = async () => {
            this.currentXhr = null;
            if (xhr.status === 200) {
                try {
                    const res = JSON.parse(xhr.responseText);
                    if (res.error) {
                        this.handleFailure(upload, res.error);
                    } else {
                        upload.newPhotoId = res.new_id;
                        await this.handleSuccess(upload);
                    }
                } catch (err) {
                    console.warn('Failed to parse upload server response:', err);
                    this.handleFailure(upload, _t('Server response error'));
                }
            } else {
                this.handleFailure(upload, _t('Server error') + ` (${xhr.status})`);
            }
        };

        xhr.onerror = () => {
            this.currentXhr = null;
            this.handleFailure(upload, _t('System error'));
        };

        xhr.onabort = () => {
            this.currentXhr = null;
            this.isProcessing = false;
        };

        xhr.send(formData);
    },

    async handleSuccess(upload) {
        upload.status = 'success';
        await this.db.deleteUpload(upload.id);

        this.updateWidgetProgress(100);
        this.showSuccessWidget(upload);

        this.isProcessing = false;

        // Process next item in queue after 5 seconds (allows user to see success state)
        setTimeout(() => {
            this.processQueue();
        }, 5000);
    },

    handleFailure(upload, errorMessage) {
        upload.status = 'failed';
        upload.error = errorMessage;
        this.db.updateUpload(upload);

        this.showFailedWidget(upload, errorMessage);
        this.isProcessing = false;
    },

    cancelUpload(uploadId) {
        if (this.currentUpload && this.currentUpload.id === uploadId && this.currentXhr) {
            this.currentXhr.abort();
        }
        this.db.deleteUpload(uploadId).then(() => {
            this.hideWidget();
            this.processQueue();
        });
    },

    showWidget(upload) {
        let widget = document.getElementById('ajp-upload-widget');
        if (!widget) {
            widget = document.createElement('div');
            widget.id = 'ajp-upload-widget';
            widget.className = 'ajp-upload-widget';
            document.body.appendChild(widget);
        }

        widget.style.opacity = '1';
        widget.style.transform = 'translateY(0)';
        widget.innerHTML = `
      <div class='ajp-upload-header'>
        <div class='ajp-upload-title'>
          <span class='ajp-spinner-small' style='display:inline-block; width:12px; height:12px; border:2px solid #fca311; border-top-color:transparent; border-radius:50%; animation: ajp-spin 1s linear infinite;'></span>
          <b>${_t('Rephoto upload')}</b>
        </div>
        <div class='ajp-upload-status' id='ajp-upload-status-text'>${_t('Waiting...')}</div>
      </div>
      <div class='ajp-upload-progress-container'>
        <div class='ajp-upload-progress-bar' id='ajp-upload-progress-bar' style='width: ${upload.progress}%'></div>
      </div>
      <div class='ajp-upload-actions'>
        <button class='ajp-upload-btn' onclick='AjpRephotoUploader.cancelUpload(${upload.id})'>${_t('Cancel')}</button>
      </div>
    `;

        // Add spinner rotation animation if not present
        if (!document.getElementById('ajp-spin-style')) {
            const style = document.createElement('style');
            style.id = 'ajp-spin-style';
            style.innerHTML = '@keyframes ajp-spin { to { transform: rotate(360deg); } }';
            document.head.appendChild(style);
        }
    },

    updateWidgetStatus(upload, text) {
        const statusText = document.getElementById('ajp-upload-status-text');
        if (statusText) {
            statusText.innerText = text;
        }
    },

    updateWidgetProgress(percent) {
        const progressBar = document.getElementById('ajp-upload-progress-bar');
        if (progressBar) {
            progressBar.style.width = `${percent}%`;
        }
    },

    showSuccessWidget(upload) {
        const widget = document.getElementById('ajp-upload-widget');
        if (!widget) return;

        // Check if user is currently on the photo page of the uploaded photo
        const isOnPhotoPage = window.location.pathname.includes(`/photo/${upload.photoId}/`);
        let viewBtnHtml = '';
        if (upload.newPhotoId) {
            viewBtnHtml = `<a class='ajp-upload-btn ajp-upload-btn-primary' href='/photo/${upload.newPhotoId}/' style='text-decoration:none; display:inline-flex; align-items:center; justify-content:center;'>${_t('View rephoto')}</a>`;
        } else if (isOnPhotoPage) {
            viewBtnHtml = `<button class='ajp-upload-btn ajp-upload-btn-primary' onclick='window.location.reload()'>${_t('Refresh page')}</button>`;
        }

        let showReturnList = false;
        try {
            showReturnList = sessionStorage.getItem('cameFromRephotoList') === 'true';
        } catch (err) {
            // Ignore sessionStorage access errors
        }

        let returnBtnHtml = '';
        if (showReturnList) {
            returnBtnHtml = `<a class='ajp-upload-btn' href='/?order1=closest&mode=rephoto' style='text-decoration:none; display:inline-flex; align-items:center; justify-content:center;'>${_t('Back to nearest photos')}</a>`;
        }

        widget.innerHTML = `
      <div class='ajp-upload-header' style='color: #4caf50;'>
        <div class='ajp-upload-title'>
          <span>✓</span>
          <b>${_t('Rephoto saved successfully!')}</b>
        </div>
      </div>
      <div class='ajp-upload-progress-container'>
        <div class='ajp-upload-progress-bar' style='width: 100%; background: #4caf50;'></div>
      </div>
      <div class='ajp-upload-actions'>
        ${viewBtnHtml}
        ${returnBtnHtml}
        <button class='ajp-upload-btn' onclick='AjpRephotoUploader.hideWidget()'>${_t('Close')}</button>
      </div>
    `;

        // Auto-hide after 5 seconds if refresh button not clicked
        setTimeout(() => {
            if (widget?.style?.opacity === '1' && !isOnPhotoPage) {
                this.hideWidget();
            }
        }, 5000);
    },

    showFailedWidget(upload, errorMessage) {
        const widget = document.getElementById('ajp-upload-widget');
        if (!widget) return;

        const uploadIdSafe = Number(upload.id) || 0;
        widget.innerHTML = `
      <div class='ajp-upload-header' style='color: #f44336;'>
        <div class='ajp-upload-title'>
          <span>⚠</span>
          <b>${_t('Error saving')}</b>
        </div>
        <div class='ajp-upload-status' style='color: #f44336;'>${_t('Error')}</div>
      </div>
      <div id='ajp-upload-error-msg' style='font-size: 11px; color: #ccc; margin: 4px 0;'></div>
      <div class='ajp-upload-actions'>
        <button class='ajp-upload-btn' onclick='AjpRephotoUploader.downloadUpload(${uploadIdSafe})'>${_t('Save to device')}</button>
        <button class='ajp-upload-btn' onclick='AjpRephotoUploader.cancelUpload(${uploadIdSafe})'>${_t('Remove from queue')}</button>
        <button class='ajp-upload-btn ajp-upload-btn-primary' onclick='AjpRephotoUploader.processQueue()'>${_t('Try again')}</button>
      </div>
    `;
        const msgEl = widget.querySelector('#ajp-upload-error-msg');
        if (msgEl) {
            msgEl.textContent = errorMessage || _t('Unknown error');
        }
    },

    hideWidget() {
        const widget = document.getElementById('ajp-upload-widget');
        if (widget) {
            widget.style.opacity = '0';
            widget.style.transform = 'translateY(20px)';
            setTimeout(() => {
                if (widget.style.opacity === '0') {
                    widget.remove();
                }
            }, 300);
        }
    },
};

// Start the uploader once the DOM is ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => AjpRephotoUploader.init());
} else {
    AjpRephotoUploader.init();
}
