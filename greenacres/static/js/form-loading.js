/**
 * Form Loading and Progress Feedback Utilities
 * Provides reusable components for showing loading states during form submission
 * and long-running operations.
 */

(function() {
    'use strict';

    /**
     * Add loading state to a button and optionally show a spinner
     * @param {HTMLElement} button - The button element to modify
     * @param {string} loadingText - Text to display while loading (default: "Processing...")
     */
    function setButtonLoading(button, loadingText) {
        if (!button) return;
        
        loadingText = loadingText || 'Processing...';
        
        // Store original state
        button.dataset.originalText = button.innerHTML;
        button.dataset.originalDisabled = button.disabled;
        
        // Set loading state
        button.disabled = true;
        
        // Clear button content
        button.innerHTML = '';
        
        // Create spinner element using DOM methods to prevent XSS
        const spinner = document.createElement('span');
        spinner.className = 'spinner-border spinner-border-sm me-2';
        spinner.setAttribute('role', 'status');
        spinner.setAttribute('aria-hidden', 'true');
        
        // Create text node for loading message
        const textNode = document.createTextNode(loadingText);
        
        // Append elements
        button.appendChild(spinner);
        button.appendChild(textNode);
    }

    /**
     * Restore button to original state
     * @param {HTMLElement} button - The button element to restore
     */
    function restoreButton(button) {
        if (!button || !button.dataset.originalText) return;
        
        button.innerHTML = button.dataset.originalText;
        button.disabled = button.dataset.originalDisabled === 'true';
        
        delete button.dataset.originalText;
        delete button.dataset.originalDisabled;
    }

    /**
     * Show a loading overlay on the entire page
     * @param {string} message - Optional message to display
     */
    function showLoadingOverlay(message) {
        message = message || 'Loading...';
        
        // Remove existing overlay if present
        hideLoadingOverlay();
        
        const overlay = document.createElement('div');
        overlay.id = 'global-loading-overlay';
        overlay.className = 'loading-overlay';

        const content = document.createElement('div');
        content.className = 'loading-content';

        const spinner = document.createElement('div');
        spinner.className = 'spinner-border text-primary mb-3';
        spinner.setAttribute('role', 'status');

        const spinnerText = document.createElement('span');
        spinnerText.className = 'visually-hidden';
        spinnerText.textContent = 'Loading...';

        spinner.appendChild(spinnerText);

        const messageEl = document.createElement('div');
        messageEl.className = 'loading-message';
        messageEl.textContent = message;

        content.appendChild(spinner);
        content.appendChild(messageEl);

        overlay.appendChild(content);
        
        document.body.appendChild(overlay);
    }

    /**
     * Hide the loading overlay
     */
    function hideLoadingOverlay() {
        const overlay = document.getElementById('global-loading-overlay');
        if (overlay) {
            overlay.remove();
        }
    }

    /**
     * Add form submission handler with loading feedback
     * Prevents double submission and shows loading state
     * @param {string|HTMLElement} formSelector - Form selector or element
     * @param {Object} options - Configuration options
     */
    function handleFormSubmit(formSelector, options) {
        options = options || {};
        const form = typeof formSelector === 'string' 
            ? document.querySelector(formSelector) 
            : formSelector;
        
        if (!form) return;

        form.addEventListener('submit', function(e) {
            // Check if already submitting
            if (form.dataset.submitting === 'true') {
                e.preventDefault();
                return false;
            }

            // Mark as submitting
            form.dataset.submitting = 'true';

            // Find submit button
            const submitButton = form.querySelector('button[type="submit"]');
            
            if (submitButton) {
                setButtonLoading(submitButton, options.loadingText);
            }

            // If overlay option is enabled
            if (options.showOverlay) {
                showLoadingOverlay(options.overlayMessage);
            }

            // For AJAX forms, prevent default and submit via fetch
            if (options.ajax) {
                e.preventDefault();

                var method = (form.method || 'POST').toUpperCase();
                var action = form.action || window.location.href;
                var formData = new FormData(form);
                var fetchOptions = {
                    method: method,
                    body: formData
                };

                // For GET, encode data into the URL and omit body
                if (method === 'GET') {
                    var params = new URLSearchParams(formData).toString();
                    if (params) {
                        action += (action.indexOf('?') === -1 ? '?' : '&') + params;
                    }
                    delete fetchOptions.body;
                }

                fetch(action, fetchOptions)
                    .then(function(response) {
                        var eventName = response.ok ? 'form:ajaxSuccess' : 'form:ajaxError';
                        var event = new CustomEvent(eventName, {
                            detail: {
                                form: form,
                                response: response
                            }
                        });
                        form.dispatchEvent(event);
                        return response;
                    })
                    .catch(function(error) {
                        var errorEvent = new CustomEvent('form:ajaxError', {
                            detail: {
                                form: form,
                                error: error
                            }
                        });
                        form.dispatchEvent(errorEvent);
                    })
                    .finally(function() {
                        form.dataset.submitting = 'false';
                        if (submitButton) {
                            restoreButton(submitButton);
                        }
                        if (options.showOverlay) {
                            hideLoadingOverlay();
                        }
                        var completeEvent = new CustomEvent('form:ajaxComplete', {
                            detail: {
                                form: form
                            }
                        });
                        form.dispatchEvent(completeEvent);
                    });

                // Prevent normal form submission
                return false;
            }

            // Allow form to submit
            return true;
        });
    }

    /**
     * Initialize loading feedback for all forms with data-loading attribute
     */
    function initAutoForms() {
        document.querySelectorAll('form[data-loading]').forEach(function(form) {
            const options = {
                loadingText: form.dataset.loadingText,
                showOverlay: form.dataset.showOverlay === 'true',
                overlayMessage: form.dataset.overlayMessage,
                ajax: form.dataset.ajax === 'true'
            };
            handleFormSubmit(form, options);
        });
    }

    // Expose public API
    window.FormLoading = {
        setButtonLoading: setButtonLoading,
        restoreButton: restoreButton,
        showLoadingOverlay: showLoadingOverlay,
        hideLoadingOverlay: hideLoadingOverlay,
        handleFormSubmit: handleFormSubmit,
        initAutoForms: initAutoForms
    };

    // Auto-initialize on DOM ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initAutoForms);
    } else {
        initAutoForms();
    }
})();
