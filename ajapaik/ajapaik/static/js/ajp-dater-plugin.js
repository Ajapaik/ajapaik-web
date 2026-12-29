(function($) {
    'use strict';
    /*global gettext*/
    /*global moment*/
    /*global submitDatingURL*/
    /*global stopDater*/
    /*global docCookies*/
    /*global interpolate*/
    /*global currentLocale*/
    /*global userIsSocialConnected*/
    var AjapaikDater = function(node, options) {
        var that = this;
        this.node = node;
        this.options = $.extend(
            {
                // Currently unused
            },
            options,
        );
        this.typingTimer = null;
        this.userInput = null;
        this.from = null;
        this.to = null;
        this.fromApproximate = false;
        this.toApproximate = false;
        this.fromLocalizationFormat = null;
        this.toLocalizationFormat = null;
        this.isRange = false;
        this.invalid = false;
        this.UI = $(
            [
                '<div class="ajp-dater-panel" id="ajp-dater-panel">',
                '   <div class="ajp-dater-header">',
                '       <div class="ajp-dater-title-wrap">',
                '           <span class="material-icons notranslate ajp-dater-title-icon" aria-hidden="true">event</span>',
                '           <h6 class="ajp-dater-title" id="ajp-dater-title"></h6>',
                '       </div>',
                '       <div class="ajp-dater-header-actions">',
                '           <button type="button" class="ajp-dater-icon-btn d-none" id="ajp-dater-open-tutorial-button" aria-expanded="false">',
                '               <span class="material-icons notranslate" aria-hidden="true">help_outline</span>',
                '           </button>',
                '           <button type="button" class="ajp-dater-icon-btn" id="ajp-dater-header-close-button">',
                '               <span class="material-icons notranslate" aria-hidden="true">close</span>',
                '           </button>',
                '       </div>',
                '   </div>',
                '   <div class="ajp-dater-body">',
                '       <div class="ajp-dater-section" id="ajp-dater-previous-datings-card"></div>',
                '       <div class="ajp-dater-tutorial" id="ajp-dater-tutorial-card">',
                '           <div id="tutorial-block"></div>',
                '           <button type="button" class="ajp-dater-icon-btn ajp-dater-tutorial-close" id="ajp-dater-close-tutorial-button">',
                '               <span class="material-icons notranslate" aria-hidden="true">close</span>',
                '           </button>',
                '       </div>',
                '       <div class="ajp-dater-anon d-none" id="ajp-dater-anonymous-user-card">',
                '           <span class="material-icons notranslate" aria-hidden="true">account_circle</span><div></div>',
                '       </div>',
                '       <div class="ajp-dater-status d-none" id="ajp-dater-feedback-card" role="status" aria-live="polite"></div>',
                '       <form class="ajp-dater-form" id="ajp-dater-form">',
                '           <div class="ajp-dater-input-row form-group">',
                '               <input id="ajp-dater-input" type="text" class="form-control ajp-dater-input" autocomplete="off" placeholder="">',
                '               <button type="button" class="ajp-dater-comment-toggle" id="ajp-dater-toggle-comment-button" aria-expanded="false">',
                '                   <span class="material-icons notranslate" aria-hidden="true">comment</span>',
                '               </button>',
                '           </div>',
                '           <div id="ajp-dater-feedback" class="ajp-dater-feedback" role="status" aria-live="polite"></div>',
                '           <input class="form-control ajp-dater-comment d-none" placeholder="" type="text" id="ajp-dater-comment">',
                '           <div class="ajp-dater-actions">',
                '               <button type="button" id="ajp-dater-cancel-button" class="btn ajp-dater-cancel-btn"></button>',
                '               <button type="submit" id="ajp-dater-submit-button" class="btn ajp-dater-submit-btn"></button>',
                '           </div>',
                '       </form>',
                '   </div>',
                '</div>',
            ].join('\n'),
        );
        this.extractUserInput = function(input) {
            let idx,
                separator,
                parts,
                output = {
                    raw: input,
                };
            that.userInput = input;
            if (input.indexOf('-') > -1) {
                idx = input.indexOf('-');
                separator = '-';
            } else if (input.indexOf('..') > -1) {
                idx = input.indexOf('..');
                separator = '..';
            }
            if (idx > -1) {
                parts = input.split(separator);
                output.from = parts[0];
                output.to = parts[1];
                output.isRange = true;
            } else {
                output.from = input;
                output.to = null;
                output.isRange = false;
            }
            return output;
        };
        this.hasGoodDashesOrDots = function(input) {
            const dashCount = (input.raw.match(/-/g) || []).length,
                dotDotCount = (input.raw.match(/\.\./g) || []).length;
            if (dashCount > 1 || dotDotCount > 1) {
                return false;
            }
            return !(dashCount > 0 && dotDotCount > 0);
        };
        this.extractApproximates = function(input) {
            if (
                input.from &&
                input.from.indexOf('(') > -1 &&
                input.from.indexOf(')') > -1
            ) {
                input.fromApproximate = true;
                input.from = input.from.replace('(', '');
                input.from = input.from.replace(')', '');
            } else {
                input.fromApproximate = false;
            }
            if (
                input.to &&
                input.to.indexOf('(') > -1 &&
                input.to.indexOf(')') > -1
            ) {
                input.toApproximate = true;
                input.to = input.to.replace('(', '');
                input.to = input.to.replace(')', '');
            } else {
                input.toApproximate = false;
            }
            return input;
        };
        this.calculateDateFormats = function(input) {
            if (input.from) {
                if (input.from.length === 4) {
                    input.fromLocalizationFormat = 'L';
                } else if (input.from.length === 7) {
                    input.fromLocalizationFormat = 'LL';
                } else if (input.from.length === 10) {
                    input.fromLocalizationFormat = 'LLL';
                }
            }
            if (input.to) {
                if (input.to.length === 4) {
                    input.toLocalizationFormat = 'L';
                } else if (input.to.length === 7) {
                    input.toLocalizationFormat = 'LL';
                } else if (input.to.length === 10) {
                    input.toLocalizationFormat = 'LLL';
                }
            }
            return input;
        };
        this.hasAtLeastOneDate = function(input) {
            return input.from || input.to;
        };
        this.endIsGreaterThanStart = function(input) {
            if (input.to && input.from) {
                return input.to > input.from;
            }
            return true;
        };
        this.getValidDates = function(input) {
            let from_ok = true,
                to_ok = true;
            if (input.from && input.from.length > 0) {
                input.from = moment(input.from, 'YYYY.MM.DD');
                from_ok = input.from.isValid();
            }
            if (input.to && input.to.length > 0) {
                input.to = moment(input.to, 'YYYY.MM.DD');
                to_ok = input.to.isValid();
            }
            input.ok = from_ok && to_ok;
            return input;
        };
        this.cleanAndValidate = function() {
            const rawVal = that.$UI.find('#ajp-dater-input').val() || '';
            let userInput = that.extractUserInput(rawVal.replaceAll(' ', ''));
            that.invalid = false;
            if (that.hasGoodDashesOrDots(userInput)) {
                userInput = that.extractApproximates(userInput);
                userInput = that.calculateDateFormats(userInput);
                if (
                    userInput.toLocalizationFormat ||
                    userInput.fromLocalizationFormat
                ) {
                    userInput = that.getValidDates(userInput);
                    if (!userInput.ok) {
                        that.invalid = true;
                    }
                    if (!that.hasAtLeastOneDate(userInput)) {
                        that.invalid = true;
                    }
                    if (!that.endIsGreaterThanStart(userInput)) {
                        that.invalid = true;
                    }
                } else {
                    that.invalid = true;
                }
            } else {
                that.invalid = true;
            }
            if (!that.invalid) {
                that.to = userInput.to;
                that.from = userInput.from;
                that.toApproximate = userInput.toApproximate;
                that.fromApproximate = userInput.fromApproximate;
                that.isRange = userInput.isRange;
                that.fromLocalizationFormat = userInput.fromLocalizationFormat;
                that.toLocalizationFormat = userInput.toLocalizationFormat;
            }
        };
        this.generateDateString = function(data) {
            let fmt, feedbackStr;
            if (data.isRange) {
                if (data.from && data.to) {
                    if (data.fromApproximate && data.toApproximate) {
                        fmt = gettext(
                            'Between approximately %(from)s and approximately %(to)s',
                        );
                        feedbackStr = interpolate(
                            fmt,
                            {
                                from: data.from
                                    .locale(currentLocale)
                                    .format(data.fromLocalizationFormat),
                                to: data.to
                                    .locale(currentLocale)
                                    .format(data.toLocalizationFormat),
                            },
                            true,
                        );
                    } else if (data.fromApproximate) {
                        fmt = gettext('Between approximately %(from)s and %(to)s');
                        feedbackStr = interpolate(
                            fmt,
                            {
                                from: data.from
                                    .locale(currentLocale)
                                    .format(data.fromLocalizationFormat),
                                to: data.to
                                    .locale(currentLocale)
                                    .format(data.toLocalizationFormat),
                            },
                            true,
                        );
                    } else if (data.toApproximate) {
                        fmt = gettext('Between %(from)s and approximately %(to)s');
                        feedbackStr = interpolate(
                            fmt,
                            {
                                from: data.from
                                    .locale(currentLocale)
                                    .format(data.fromLocalizationFormat),
                                to: data.to
                                    .locale(currentLocale)
                                    .format(data.toLocalizationFormat),
                            },
                            true,
                        );
                    } else {
                        fmt = gettext('Between %(from)s and %(to)s');
                        feedbackStr = interpolate(
                            fmt,
                            {
                                from: data.from
                                    .locale(currentLocale)
                                    .format(data.fromLocalizationFormat),
                                to: data.to
                                    .locale(currentLocale)
                                    .format(data.toLocalizationFormat),
                            },
                            true,
                        );
                    }
                } else if (data.from) {
                    if (data.fromApproximate) {
                        fmt = gettext('After approximately %(from)s');
                        feedbackStr = interpolate(
                            fmt,
                            {
                                from: data.from
                                    .locale(currentLocale)
                                    .format(data.fromLocalizationFormat),
                            },
                            true,
                        );
                    } else {
                        fmt = gettext('After %(from)s');
                        feedbackStr = interpolate(
                            fmt,
                            {
                                from: data.from
                                    .locale(currentLocale)
                                    .format(data.fromLocalizationFormat),
                            },
                            true,
                        );
                    }
                } else if (data.to) {
                    if (data.toApproximate) {
                        fmt = gettext('Before approximately %(to)s');
                        feedbackStr = interpolate(
                            fmt,
                            {
                                to: data.to
                                    .locale(currentLocale)
                                    .format(data.toLocalizationFormat),
                            },
                            true,
                        );
                    } else {
                        fmt = gettext('Before %(to)s');
                        feedbackStr = interpolate(
                            fmt,
                            {
                                to: data.to
                                    .locale(currentLocale)
                                    .format(data.toLocalizationFormat),
                            },
                            true,
                        );
                    }
                }
            } else {
                if (data.from) {
                    if (data.fromApproximate) {
                        fmt = gettext('Approximately %(date)s');
                        feedbackStr = interpolate(
                            fmt,
                            {
                                date: data.from
                                    .locale(currentLocale)
                                    .format(data.fromLocalizationFormat),
                            },
                            true,
                        );
                    } else {
                        feedbackStr = data.from
                            .locale(currentLocale)
                            .format(data.fromLocalizationFormat)
                            .toString();
                    }
                }
            }
            return feedbackStr;
        };
        this.showFeedbackError = function(message) {
            that.$UI.find('#ajp-dater-feedback-card').addClass('d-none');
            that.$UI
                .find('#ajp-dater-feedback')
                .addClass('ajp-dater-feedback-error')
                .text(message)
                .show();
        };
        this.giveFeedback = function(showEmptyError) {
            const formGroup = that.$UI.find('.form-group'),
                inputEl = that.$UI.find('#ajp-dater-input'),
                feedbackDiv = that.$UI.find('#ajp-dater-feedback'),
                submitButton = that.$UI.find('#ajp-dater-submit-button'),
                rawVal = (inputEl.val() || '').trim();

            if (that.disableFeedback) {
                return;
            }
            if (!rawVal && !showEmptyError) {
                that.invalid = true;
                formGroup.removeClass('has-error');
                inputEl.removeClass('is-invalid');
                submitButton.removeClass('is-ready');
                feedbackDiv.removeClass('ajp-dater-feedback-error').empty();
                return;
            }

            that.cleanAndValidate();
            if (that.invalid) {
                formGroup.addClass('has-error');
                inputEl.addClass('is-invalid');
                submitButton.removeClass('is-ready');
                feedbackDiv
                    .addClass('ajp-dater-feedback-error')
                    .text(gettext('Invalid input, see help text.'))
                    .show();
            } else {
                formGroup.removeClass('has-error');
                inputEl.removeClass('is-invalid');
                submitButton.addClass('is-ready');
                feedbackDiv
                    .removeClass('ajp-dater-feedback-error')
                    .text(that.generateDateString(that) || '')
                    .show();
            }
        };
        this.getAccuracyID = function(payload) {
            if (that.fromLocalizationFormat === 'LLL') {
                payload.start_accuracy = 0;
            } else if (that.fromLocalizationFormat === 'LL') {
                payload.start_accuracy = 1;
            } else if (that.fromLocalizationFormat === 'L') {
                payload.start_accuracy = 2;
            }
            if (that.toLocalizationFormat === 'LLL') {
                payload.end_accuracy = 0;
            } else if (that.toLocalizationFormat === 'LL') {
                payload.end_accuracy = 1;
            } else if (that.toLocalizationFormat === 'L') {
                payload.end_accuracy = 2;
            }
            return payload;
        };
        this.submitConfirmation = function(id) {
            if (typeof window.reportDaterConfirmSubmit === 'function') {
                window.reportDaterConfirmSubmit();
            }
            $.ajax({
                type: 'POST',
                url: submitDatingURL,
                data: {
                    id: id,
                    csrfmiddlewaretoken: docCookies.getItem('csrftoken'),
                },
                success: function() {
                    if (typeof window.updateDatings === 'function') {
                        window.updateDatings();
                    }
                    that.giveDatingSubmittedFeedback(true);
                    that.$UI.find('#ajp-dater-feedback').hide();
                    that.disableFeedback = true;
                },
                error: function() {
                    that.showFeedbackError(gettext('Server received invalid data.'));
                },
            });
        };
        this.submit = function() {
            that.giveFeedback(true);
            if (!that.invalid) {
                let payload = {
                        photo: that.photo,
                        raw: that.userInput,
                        start_approximate: that.fromApproximate,
                        end_approximate: that.toApproximate,
                        csrfmiddlewaretoken: docCookies.getItem('csrftoken'),
                    },
                    comment = that.$UI.find('#ajp-dater-comment').val();
                if (comment) {
                    payload.comment = comment;
                }
                payload = that.getAccuracyID(payload);
                if (that.from) {
                    payload.start = that.from.format('YYYY-MM-DD');
                }
                if (that.to) {
                    payload.end = that.to.format('YYYY-MM-DD');
                }
                if (
                    payload.comment &&
                    typeof window.reportDaterSubmitWithComment === 'function'
                ) {
                    window.reportDaterSubmitWithComment();
                } else if (typeof window.reportDaterSubmit === 'function') {
                    window.reportDaterSubmit();
                }
                if (payload.start || payload.end) {
                    $.ajax({
                        type: 'POST',
                        url: submitDatingURL,
                        data: payload,
                        success: function() {
                            if (typeof window.updateDatings === 'function') {
                                window.updateDatings();
                            }
                            that.giveDatingSubmittedFeedback();
                            that.$UI.find('#ajp-dater-feedback').hide();
                            that.$UI.find('#ajp-dater-submit-button').hide();
                            that.$UI.find('#ajp-dater-comment').addClass('d-none');
                            that.$UI.find('.ajp-dater-input-row').hide();
                            that.$UI.find('#ajp-dater-input').hide();
                            that.$UI.find('#ajp-dater-toggle-comment-button').hide();
                            that.$UI
                                .find('#ajp-dater-cancel-button')
                                .attr('title', gettext('Close'))
                                .text(gettext('Close'));
                            that.$UI.find('#ajp-dater-previous-datings-card').show();
                            that.disableFeedback = true;
                        },
                        error: function() {
                            that.showFeedbackError(gettext('Server received invalid data.'));
                        },
                    });
                }
            }
        };
        this.resolveDatingUserName = function(item) {
            return (
                item.fb_name ||
                item.google_plus_name ||
                item.full_name ||
                gettext('Anonymous user')
            );
        };
        this.buildPreviousDatingsDiv = function(datings) {
            const previousDatings = that.$UI.find('#ajp-dater-previous-datings-card');
            previousDatings.empty();
            const list = $('<div class="ajp-dater-previous-list"></div>');
            $.each(datings, function(k, v) {
                const parsedInput = that.getValidDates(
                    that.calculateDateFormats(
                        that.extractApproximates(that.extractUserInput(v.raw)),
                    ),
                );
                const row = $('<div class="ajp-dater-previous-item"></div>');
                const meta = $('<div class="ajp-dater-previous-meta"></div>');
                const headline = $('<div class="ajp-dater-previous-headline"></div>');
                if (v.profile_id) {
                    const authorLink = $('<a class="ajp-dater-previous-author"></a>')
                        .attr('href', '/user/' + encodeURIComponent(v.profile_id))
                        .text(that.resolveDatingUserName(v));
                    headline.append(authorLink);
                } else {
                    headline.append(
                        $('<strong class="ajp-dater-previous-author"></strong>').text(
                            gettext('MUIS'),
                        ),
                    );
                }
                headline.append(
                    $('<span class="ajp-dater-previous-date"></span>').text(
                        that.generateDateString(parsedInput) || v.raw || '',
                    ),
                );
                meta.append(headline);
                if (v.comment) {
                    meta.append(
                        $('<div class="ajp-dater-previous-comment"></div>').text(
                            '"' + v.comment + '"',
                        ),
                    );
                }
                const confirmBtn = $(
                    '<button type="button" class="ajp-dater-confirm-button"></button>',
                )
                    .toggleClass('done', Boolean(v.this_user_has_confirmed))
                    .attr('data-id', v.id)
                    .attr('title', gettext('Confirm dating'))
                    .attr('aria-label', gettext('Confirm dating'))
                    .append(
                        $('<span class="material-icons notranslate" aria-hidden="true"></span>').text(
                            'thumb_up',
                        ),
                    )
                    .append(
                        $('<span class="ajp-dater-confirm-count"></span>').text(
                            v.confirmation_count,
                        ),
                    );
                row.append(meta, confirmBtn);
                list.append(row);
            });
            previousDatings.append(list);
        };
        this.giveDatingSubmittedFeedback = function(confirmation) {
            const fmt = confirmation
                ? gettext('Confirming a dating earned you %(points)s points.')
                : gettext('Submitting a dating earned you %(points)s points.');
            const points = confirmation
                ? window.datingConfirmationPointsSetting
                : window.datingPointsSetting;
            const feedbackStr = interpolate(fmt, { points: points }, true);
            const card = that.$UI.find('#ajp-dater-feedback-card').empty();
            card.append(
                $('<span class="material-icons notranslate ajp-dater-status-icon" aria-hidden="true"></span>').text(
                    'check_circle',
                ),
            );
            const copy = $('<div class="ajp-dater-status-copy"></div>')
                .append($('<strong></strong>').text(gettext('Thanks!')))
                .append($('<span></span>').text(feedbackStr));
            card.append(copy).removeClass('d-none');
        };
        this.$UI = $(this.node);
        this.$UI.html(this.UI);
        this.initializeDater();
    };
    AjapaikDater.prototype = {
        constructor: AjapaikDater,
        openDatingAuthModal: function() {
            if (window.openAuthModal) {
                window.openAuthModal('add-dating');
            } else {
                window.openLoginModal('add-dating');
            }
        },
        closeDaterPanel: function(e) {
            e.preventDefault();
            gtag('event', 'close_dater', { 'category': 'Photoview' });
            if (typeof window.stopDater === 'function') {
                window.stopDater();
                if (typeof window.reportCloseDater === 'function') {
                    window.reportCloseDater();
                }
            }
        },
        setTutorialVisible: function(visible, persistCookie) {
            const tutorialCard = this.$UI.find('#ajp-dater-tutorial-card');
            const openBtn = this.$UI.find('#ajp-dater-open-tutorial-button');
            tutorialCard.toggle(visible);
            openBtn
                .toggleClass('d-none', visible)
                .attr('aria-expanded', String(visible));
            if (persistCookie) {
                docCookies.setItem(
                    'ajapaik_closed_dater_instructions',
                    !visible,
                    'Fri, 31 Dec 9999 23:59:59 GMT',
                    '/',
                    document.domain,
                    false,
                );
            }
        },
        renderTutorialList: function() {
            const tutorialItems = [
                {
                    label: gettext('Use YYYY.MM.DD format (MM.DD not obligatory)'),
                    example: gettext('1878 | 1902.02 | 1991.08.21'),
                },
                {
                    label: gettext(
                        'Mark date ranges or before/after with either "-" or ".."',
                    ),
                    example: gettext(
                        '1910-1920 | 1978.05.20..1978.06.27 | -1920 | 1935..',
                    ),
                },
                {
                    label: gettext('Approximate date in brackets'),
                    example: gettext('(1944) | (1940.05)..1941.08.21'),
                },
            ];
            const tutorialList = $('<ul class="ajp-dater-tutorial-list"></ul>');
            $.each(tutorialItems, function(idx, item) {
                const li = $('<li></li>');
                li.append(
                    $('<span class="ajp-dater-tutorial-label"></span>').text(
                        item.label,
                    ),
                );
                li.append(
                    $('<code class="ajp-dater-tutorial-example"></code>').text(
                        item.example,
                    ),
                );
                tutorialList.append(li);
            });
            this.$UI
                .find('#ajp-dater-tutorial-card #tutorial-block')
                .empty()
                .append(tutorialList);
        },
        toggleCommentInput: function(e) {
            e.preventDefault();
            const target = this.$UI.find('#ajp-dater-comment');
            const isOpening = target.hasClass('d-none');
            target.toggleClass('d-none', !isOpening);
            this.$UI
                .find('#ajp-dater-toggle-comment-button')
                .toggleClass('is-active', isOpening)
                .attr('aria-expanded', String(isOpening));
            if (isOpening) {
                target.trigger('focus');
                if (typeof window.reportDaterOpenComment === 'function') {
                    window.reportDaterOpenComment();
                }
            }
        },
        configureMomentLocales: function() {
            // TODO: More generic implementation
            moment.locale('et', {
                longDateFormat: {
                    LLL: 'D. MMMM YYYY',
                    LL: 'MMMM YYYY',
                    L: 'YYYY',
                },
            });
            moment.locale('fi', {
                longDateFormat: {
                    LLL: 'Do MMMM[ta] YYYY',
                    LL: 'MMMM[ta] YYYY',
                    L: 'YYYY',
                },
            });
            moment.locale('en', {
                longDateFormat: {
                    LLL: 'D MMMM YYYY',
                    LL: 'MMMM YYYY',
                    L: 'YYYY',
                },
            });
        },
        initializeDater: function() {
            const that = this;
            that.$UI.find('#ajp-dater-title').text(gettext('Date'));
            that.$UI
                .find('#ajp-dater-header-close-button')
                .attr('title', gettext('Close'))
                .attr('aria-label', gettext('Close'))
                .on('click', function(e) {
                    that.closeDaterPanel(e);
                });
            that.$UI
                .find('#ajp-dater-close-tutorial-button')
                .attr('title', gettext('Close'))
                .attr('aria-label', gettext('Close'))
                .on('click', function() {
                    that.setTutorialVisible(false, true);
                });
            that.$UI
                .find('#ajp-dater-open-tutorial-button')
                .attr('title', gettext('Use YYYY.MM.DD format (MM.DD not obligatory)'))
                .attr('aria-label', gettext('Use YYYY.MM.DD format (MM.DD not obligatory)'))
                .on('click', function() {
                    that.setTutorialVisible(true, true);
                    if (typeof window.reportDaterOpenTutorial === 'function') {
                        window.reportDaterOpenTutorial();
                    }
                });
            that.$UI
                .find('#ajp-dater-input')
                .attr('placeholder', gettext('YYYY.MM.DD'))
                .attr('aria-label', gettext('Date'))
                .on('change textInput input', function() {
                    that.disableFeedback = false;
                    that.$UI.find('#ajp-dater-feedback').show();
                    clearTimeout(that.typingTimer);
                    that.typingTimer = setTimeout(that.giveFeedback, 400);
                })
                .on('focus', function() {
                    window.datingFocused = true;
                })
                .on('blur', function() {
                    window.datingFocused = false;
                });
            that.$UI
                .find('#ajp-dater-cancel-button')
                .attr('title', gettext('Cancel'))
                .text(gettext('Cancel'))
                .on('click', function(e) {
                    that.closeDaterPanel(e);
                });
            that.$UI
                .find('#ajp-dater-submit-button')
                .attr('title', gettext('Submit'))
                .text(gettext('Submit'))
                .on('click', function(e) {
                    e.preventDefault();
                    that.submit();
                });
            that.$UI
                .find('#ajp-dater-comment')
                .on('focus', function() {
                    window.datingFocused = true;
                })
                .on('blur', function() {
                    window.datingFocused = false;
                })
                .attr('placeholder', gettext('Comment your dating'))
                .attr('aria-label', gettext('Comment your dating'));
            that.$UI
                .find('#ajp-dater-toggle-comment-button')
                .attr('title', gettext('Comment your dating'))
                .attr('aria-label', gettext('Comment your dating'))
                .on('click', function(e) {
                    that.toggleCommentInput(e);
                });
            that.$UI
                .find('#ajp-dater-previous-datings-card')
                .on('click', '.ajp-dater-confirm-button', function() {
                    window.confirmDating($(this).data('id'));
                });
            that.renderTutorialList();
            that.setTutorialVisible(
                docCookies.getItem('ajapaik_closed_dater_instructions') !== 'true',
                false,
            );
            const loginBtn = $(
                '<button type="button" class="btn btn-sm ajp-login-submit-btn ajp-dater-login-btn"></button>',
            ).text(gettext('Log in'));
            that.$UI
                .find('#ajp-dater-anonymous-user-card')
                .find('div')
                .empty()
                .append(loginBtn);
            that.$UI
                .find('#ajp-dater-anonymous-user-card')
                .on('click', 'span, .ajp-dater-login-btn', function() {
                    that.openDatingAuthModal();
                });
            window.confirmDating = function(id) {
                if (!userIsSocialConnected) {
                    that.openDatingAuthModal();
                    return;
                }
                if (typeof window.reportDaterConfirmSubmit === 'function') {
                    window.reportDaterConfirmSubmit();
                }
                that.submitConfirmation(id);
            };
            that.configureMomentLocales();
        },
        initializeDaterState: function(state) {
            const that = this,
                loginDiv = that.$UI.find('#ajp-dater-anonymous-user-card'),
                previousDatings = that.$UI.find('#ajp-dater-previous-datings-card');
            this.photo = state.photoId;
            this.disableFeedback = false;
            this.invalid = false;
            that.$UI.find('.ajp-dater-input-row').show();
            that.$UI
                .find('#ajp-dater-cancel-button')
                .attr('title', gettext('Cancel'))
                .text(gettext('Cancel'));
            that.$UI.find('#ajp-dater-submit-button').show().removeClass('is-ready');
            that.$UI.find('#ajp-dater-input').show().removeClass('is-invalid');
            that.$UI.find('#ajp-dater-comment').addClass('d-none');
            that.$UI
                .find('#ajp-dater-toggle-comment-button')
                .show()
                .removeClass('is-active')
                .attr('aria-expanded', 'false');
            that.$UI
                .find('#ajp-dater-feedback')
                .removeClass('ajp-dater-feedback-error')
                .empty()
                .hide();
            that.$UI.find('#ajp-dater-feedback-card').addClass('d-none');
            if (userIsSocialConnected) {
                loginDiv.addClass('d-none');
                that.$UI.find('#ajp-dater-form').show();
                that.setTutorialVisible(
                    docCookies.getItem('ajapaik_closed_dater_instructions') !== 'true',
                    false,
                );
            } else {
                loginDiv.removeClass('d-none');
                that.$UI.find('#ajp-dater-form').hide();
                that.$UI.find('#ajp-dater-tutorial-card').hide();
                that.$UI.find('#ajp-dater-open-tutorial-button').addClass('d-none');
            }
            if (state.previousDatings && state.previousDatings.length > 0) {
                that.buildPreviousDatingsDiv(state.previousDatings);
                previousDatings.show();
            } else {
                previousDatings.hide();
            }
            if (userIsSocialConnected) {
                setTimeout(function() {
                    that.$UI.find('#ajp-dater-input').focus();
                }, 0);
            }
        },
    };
    $.fn.AjapaikDater = function(options) {
        return this.each(function() {
            $(this).data('AjapaikDater', new AjapaikDater(this, options));
        });
    };
})(jQuery);
