// Each tool's options: the dialog a tool screen asks before it runs
// (js/local.js), the form a chain's step is set with (js/chain.js), and the
// short words the Runs list and a chain's steps show them with. The values
// and their defaults are the server's (app/actions/<name>.py Options); the
// browser twins take the same ones (js/local/<name>.js).
const ToolOptions = {
  defaults: {
    extract_pages: { pages: "" },
    delete_pages: { pages: "" },
    split_pages: { mode: "every" , every: 1 , pages: "" },
    split_bookmarks: { level: 1 , front_matter: true , inner_bookmarks: true , numbered: true },
    split_size: { max_mb: 10 },
    split_text: { text: "" , match_case: false },
    alternate_mix: { reverse: false },
    visual_combine: { pages: [] },
    merge: { bookmarks: true },
    extract_text: { pages: "all" , page_marks: true },
    grayscale: {},
    images_to_pdf: { page: "fit" , margin: 0 },
    crop: { top: 0 , right: 0 , bottom: 0 , left: 0 , unit: "mm" , pages: "all" },
    protect: { open_password: "" , owner_password: "" , allow_print: true , allow_copy: true , allow_edit: true },
    unprotect: { password: "" },
    repair: {},
    rotate: { angle: 90 , pages: "all" },
    compress: { level: "lossless" , image_dpi: 150 },
    resize_pages: { size: "a4" , margin: 0 , pages: "all" },
    reverse_pages: {},
    add_blank_pages: { where: "each" , pages: "" , count: 1 },
    remove_blank_pages: { scans: true },
    split_spreads: { cut: "wide" , right_first: false , pages: "all" },
    n_up: { per_sheet: 2 , size: "a4" , margin: 5 , border: false },
    booklet: { size: "a4" , margin: 5 , right_to_left: false },
    page_numbers: { text: "{page}" , position: "bottom-center" , start: 1 , size: 10 , margin: 10 , pages: "all" },
    add_watermark: { text: "" , direction: "diagonal" , color: "gray" , opacity: 25 , behind: false , pages: "all" },
    extract_images: { pages: "all" , smallest: 32 },
    pdf_to_images: { format: "jpg" , dpi: 150 , pages: "all" },
    edit_metadata: { title: "" , author: "" , subject: "" , keywords: "" , clear: false },
    add_bookmarks: { outline: "" },
    flatten: {},
    extract_attachments: {},
    clean: { details: true , attachments: true , scripts: true , comments: false },
    linearize: {},
    remove_watermarks: { mode: "remove" , phrases: [] , regexes: [] , builtin: true , min_confidence: 0.5 , detectors: [] , picked: [] },
  },

  // The dialogs that only list their options, a field each: [ option , kind ,
  // word , more ]. word is the label's key under options, with _help for its
  // help and _<value> for a choice's words; kind is pages, choice, number,
  // check, text or lines.
  forms: {
    resize_pages: [ [ "size" , "choice" , "paper" , [ "a3" , "a4" , "a5" , "letter" , "legal" ] ] , [ "margin" , "number" , "margin_mm" , [ 0 , 100 ] ] , [ "pages" , "pages" ] ],
    add_blank_pages: [ [ "where" , "choice" , "blank_where" , [ "each" , "start" , "end" , "after" , "even" ] ] , [ "count" , "number" , "blank_count" , [ 1 , 100 , 1 ] ] ,
      [ "pages" , "text" , "blank_pages" , 500 ] ],
    remove_blank_pages: [ [ "scans" , "check" , "blank_scans" ] ],
    split_spreads: [ [ "cut" , "choice" , "spread_cut" , [ "wide" , "sides" , "stacked" ] ] , [ "right_first" , "check" , "spread_right_first" ] , [ "pages" , "pages" ] ],
    n_up: [ [ "per_sheet" , "choice" , "per_sheet" , [ 2 , 4 , 6 , 8 , 9 , 16 ] ] , [ "size" , "choice" , "paper" , [ "a3" , "a4" , "a5" , "letter" , "legal" ] ] ,
      [ "margin" , "number" , "margin_mm" , [ 0 , 50 ] , "sheet_help" ] , [ "border" , "check" , "sheet_border" ] ],
    booklet: [ [ "size" , "choice" , "paper" , [ "a3" , "a4" , "letter" , "legal" ] , "booklet_help" ] , [ "margin" , "number" , "margin_mm" , [ 0 , 50 ] , "sheet_help" ] ,
      [ "right_to_left" , "check" , "booklet_right_to_left" ] ],
    page_numbers: [ [ "text" , "text" , "stamp_text" , 200 ] ,
      [ "position" , "choice" , "stamp_position" , [ "bottom-center" , "bottom-right" , "bottom-left" , "top-center" , "top-right" , "top-left" ] ] ,
      [ "start" , "number" , "stamp_start" , [ 0 , 1000000 , 1 ] ] , [ "size" , "number" , "stamp_size" , [ 4 , 72 ] ] , [ "margin" , "number" , "margin_mm" , [ 0 , 100 ] ] , [ "pages" , "pages" ] ],
    add_watermark: [ [ "text" , "text" , "mark_text" , 100 ] , [ "direction" , "choice" , "mark_direction" , [ "diagonal" , "straight" ] ] ,
      [ "color" , "choice" , "mark_color" , [ "gray" , "red" , "blue" , "black" ] ] , [ "opacity" , "number" , "mark_opacity" , [ 5 , 100 , 1 ] ] ,
      [ "behind" , "check" , "mark_behind" ] , [ "pages" , "pages" ] ],
    extract_images: [ [ "pages" , "pages" ] , [ "smallest" , "number" , "smallest" , [ 0 , 10000 , 1 ] ] ],
    pdf_to_images: [ [ "format" , "choice" , "picture_format" , [ "jpg" , "png" ] ] , [ "dpi" , "number" , "picture_dpi" , [ 36 , 600 , 1 ] , "image_dpi_help" ] , [ "pages" , "pages" ] ],
    edit_metadata: [ [ "title" , "text" , "detail_title" , 500 , "detail_help" ] , [ "author" , "text" , "detail_author" , 500 ] , [ "subject" , "text" , "detail_subject" , 500 ] ,
      [ "keywords" , "text" , "detail_keywords" , 500 ] , [ "clear" , "check" , "detail_clear" ] ],
    add_bookmarks: [ [ "outline" , "lines" , "outline" ] ],
    clean: [ [ "details" , "check" , "clean_details" ] , [ "attachments" , "check" , "clean_attachments" ] , [ "scripts" , "check" , "clean_scripts" ] , [ "comments" , "check" , "clean_comments" ] ],
  },

  // What each of those needs before it can start: a language.yaml code under
  // local.errors, or "".
  missing( action , values ) {
    if ( ( action === "page_numbers" || action === "add_watermark" ) && !values.text.trim() ) return "words_needed";
    if ( action === "add_blank_pages" && values.where === "after" && !values.pages.trim() ) return "pages_needed";
    if ( action === "edit_metadata" && !values.clear && ![ "title" , "author" , "subject" , "keywords" ].some( ( name ) => values[ name ].trim() ) ) return "details_needed";
    if ( action === "add_bookmarks" && !values.outline.trim() ) return "bookmarks_needed";
    if ( action === "clean" && !Object.values( values ).some( Boolean ) ) return "nothing_chosen";
    return "";
  },

  formFields( action , chosen ) {
    return this.forms[ action ].map( ( [ name , kind , word , more , help ] ) => {
      if ( kind === "pages" ) {
        return { name , label: I18n.get( "options.pages" ) , value: chosen[ name ] === "all" ? "" : chosen[ name ] , maxLength: 500 , placeholder: "1-3, 7, 10-" , help: I18n.get( "options.pages_help" ) };
      }
      const field = { name , label: I18n.get( "options." + word ) , value: chosen[ name ] , help: I18n.get( "options." + ( help || word + "_help" ) ) || undefined };
      if ( kind === "check" ) return Object.assign( field , { type: "checkbox" } );
      if ( kind === "number" ) return Object.assign( field , { type: "number" , required: true , min: more[ 0 ] , max: more[ 1 ] , step: more[ 2 ] || "any" } );
      if ( kind === "text" ) return Object.assign( field , { maxLength: more } );
      if ( kind === "lines" ) return Object.assign( field , { type: "textarea" , rows: 8 , placeholder: "1 Introduction\n5 Methods\n  6 Participants" } );
      return Object.assign( field , { type: "select" , value: String( chosen[ name ] ) ,
        options: more.map( ( value ) => ( { value: String( value ) , label: typeof value === "number" ? String( value ) : I18n.get( "options." + word + "_" + value ) } ) ) } );
    } );
  },

  readForm( action , values ) {
    const read = Object.fromEntries( this.forms[ action ].map( ( [ name , kind ] ) => {
      const value = values[ name ];
      if ( kind === "check" ) return [ name , Boolean( value ) ];
      if ( kind === "pages" ) return [ name , String( value || "" ).trim() || "all" ];
      return [ name , typeof this.defaults[ action ][ name ] === "number" ? Number( value ) : String( value || "" ) ];
    } ) );
    const missing = this.missing( action , read );
    if ( missing ) throw new Error( I18n.get( "local.errors." + missing ) );
    return read;
  },

  // The tools a chain can hold, in the order its picker lists them.
  chainable: [ "rotate" , "crop" , "resize_pages" , "reverse_pages" , "add_blank_pages" , "remove_blank_pages" , "split_spreads" , "n_up" , "booklet" ,
    "extract_pages" , "delete_pages" , "split_bookmarks" , "split_pages" , "split_size" , "split_text" , "page_numbers" , "add_watermark" , "remove_watermarks" ,
    "grayscale" , "edit_metadata" , "add_bookmarks" , "flatten" , "clean" , "compress" , "linearize" , "repair" ,
    "extract_text" , "extract_images" , "pdf_to_images" , "extract_attachments" ],

  // Tools that make no PDF, so nothing can follow them in a chain.
  last: [ "extract_text" , "extract_images" , "pdf_to_images" , "extract_attachments" ],

  // Tools that join several files in one run: the fewest and the most
  // (Action.several). Their files are put in order first (js/arrange.js).
  several: { merge: [ 2 , 500 ] , alternate_mix: [ 2 , 2 ] , visual_combine: [ 1 , 100 ] , images_to_pdf: [ 1 , 1000 ] },

  // What stops other tools from reading a PDF, but not these (Action.accepts).
  accepts: { repair: [ "damaged" , "not_pdf" ] , unprotect: [ "password" ] , images_to_pdf: [ "not_pdf" ] },

  // Options that are passwords (Action.secrets): never kept for next time.
  secrets: { protect: [ "open_password" , "owner_password" ] , unprotect: [ "password" ] },

  accepted( action , error ) {
    return ( this.accepts[ action ] || [] ).includes( error );
  },

  withoutSecrets( action , options ) {
    return Object.assign( {} , options , Object.fromEntries( ( this.secrets[ action ] || [] ).map( ( name ) => [ name , "" ] ) ) );
  },

  // How deep a chain's split may go, since it cannot look at the PDF first.
  chainLevels: 6,

  name( action ) {
    return I18n.get( "actions." + action + ".name" ) || action;
  },

  merged( action , options ) {
    return Object.assign( {} , this.defaults[ action ] || {} , options || {} );
  },

  // Whether these options can run in this browser at all (compress's
  // picture shrinking needs the server's Pillow, and drawing pages a canvas
  // that works off the page).
  onDevice( action , options ) {
    if ( action === "pdf_to_images" ) return typeof OffscreenCanvas === "function";
    if ( action === "compress" ) return this.merged( action , options ).level === "lossless";
    return Boolean( this.defaults[ action ] );
  },

  // Words for the options: "Rotate · 90°, pages all".
  summary( action , options ) {
    const name = this.name( action );
    const chosen = this.merged( action , options );
    if ( action === "split_bookmarks" ) return name + " · " + I18n.get( "actions.split_bookmarks.summary" ).replace( "{level}" , chosen.level );
    if ( action === "extract_pages" || action === "delete_pages" ) {
      return name + " · " + I18n.get( "actions." + action + ".summary" ).replace( "{pages}" , chosen.pages );
    }
    if ( action === "split_pages" ) {
      return name + " · " + ( chosen.mode === "at"
        ? I18n.get( "actions.split_pages.summary_at" ).replace( "{pages}" , chosen.pages )
        : I18n.get( "actions.split_pages.summary_every" ).replace( "{count}" , chosen.every ) );
    }
    if ( action === "rotate" ) {
      return name + " · " + I18n.get( "actions.rotate.summary" ).replace( "{angle}" , chosen.angle ).replace( "{pages}" , chosen.pages || "all" );
    }
    if ( action === "split_size" ) return name + " · " + I18n.get( "actions.split_size.summary" ).replace( "{size}" , chosen.max_mb );
    if ( action === "split_text" ) return name + " · " + I18n.get( "actions.split_text.summary" ).replace( "{text}" , chosen.text );
    if ( action === "extract_text" ) return name + " · " + I18n.get( "actions.extract_text.summary" ).replace( "{pages}" , chosen.pages || "all" );
    if ( action === "crop" ) {
      return name + " · " + I18n.get( "actions.crop.summary" ).replace( "{top}" , chosen.top ).replace( "{right}" , chosen.right )
        .replace( "{bottom}" , chosen.bottom ).replace( "{left}" , chosen.left ).replace( "{unit}" , chosen.unit );
    }
    if ( action === "remove_watermarks" ) {
      if ( chosen.picked && chosen.picked.length ) return name + " · " + I18n.get( "actions.remove_watermarks.summary_picked" ).replace( "{count}" , chosen.picked.length );
      if ( chosen.mode === "check" ) return name + " · " + I18n.get( "actions.remove_watermarks.summary_check" );
      return name + " · " + I18n.get( "actions.remove_watermarks.summary_remove" ).replace( "{percent}" , Math.round( chosen.min_confidence * 100 ) );
    }
    if ( action === "compress" ) {
      return name + " · " + ( chosen.level === "images"
        ? I18n.get( "actions.compress.summary_images" ).replace( "{dpi}" , chosen.image_dpi )
        : I18n.get( "actions.compress.summary_lossless" ) );
    }
    const words = this.forms[ action ] ? I18n.get( "actions." + action + ".summary" ) : "";
    if ( words ) {
      return name + " · " + words.replace( /\{(\w+)\}/g , ( whole , key ) => key === "size" ? I18n.get( "options.paper_" + chosen.size ) : chosen[ key ] === undefined ? whole : String( chosen[ key ] ) );
    }
    return name;
  },

  // Dom.form fields for action, starting from options. jobs, on a tool
  // screen, are the PDFs it will run on, with what reading them found
  // (job.info.levels): a split then offers only levels they have.
  fields( action , options , jobs ) {
    const chosen = this.merged( action , options );
    if ( this.forms[ action ] ) return this.formFields( action , chosen );
    if ( action === "split_bookmarks" ) {
      const known = jobs && jobs.length && jobs.every( ( job ) => job.info && job.info.levels );
      const depth = known ? Math.max( 1 , ...jobs.map( ( job ) => job.info.levels.length ) ) : this.chainLevels;
      const levels = Array.from( { length: depth } , ( unused , index ) => {
        const label = I18n.get( "split.level_option" ).replace( "{level}" , index + 1 );
        const counts = known && jobs.length === 1 ? I18n.get( "split.level_count" ).replace( "{count}" , jobs[ 0 ].info.levels[ index ] ) : "";
        return { value: String( index + 1 ) , label: label + counts };
      } );
      return [
        { name: "level" , label: I18n.get( "split.level" ) , type: "select" , options: levels , value: String( Math.min( chosen.level , depth ) ) ,
          help: I18n.get( known ? "split.level_help" : "options.split_level_help" ) },
        { name: "front_matter" , label: I18n.get( "split.front_matter" ) , type: "checkbox" , value: chosen.front_matter },
        { name: "inner_bookmarks" , label: I18n.get( "split.inner_bookmarks" ) , type: "checkbox" , value: chosen.inner_bookmarks },
        { name: "numbered" , label: I18n.get( "split.numbered" ) , type: "checkbox" , value: chosen.numbered },
      ];
    }
    if ( action === "extract_pages" || action === "delete_pages" ) {
      return [
        { name: "pages" , label: I18n.get( "options." + action + "_pages" ) , value: chosen.pages , required: true , maxLength: 500 ,
          placeholder: "1-3, 7, 10-" , help: I18n.get( "options.chosen_pages_help" ) },
      ];
    }
    if ( action === "split_pages" ) {
      return [
        { name: "mode" , label: I18n.get( "options.split_mode" ) , type: "select" , value: chosen.mode , options: [ "every" , "at" ].map( ( mode ) => (
          { value: mode , label: I18n.get( "options.split_mode_" + mode ) } ) ) },
        { name: "every" , label: I18n.get( "options.split_every" ) , type: "number" , min: 1 , max: 100000 , value: chosen.every ,
          help: I18n.get( "options.split_every_help" ) },
        { name: "pages" , label: I18n.get( "options.split_at" ) , value: chosen.pages , maxLength: 500 , placeholder: "5, 12, 30" ,
          help: I18n.get( "options.split_at_help" ) },
      ];
    }
    const text = ( key ) => I18n.get( "options." + key );
    const pagesField = { name: "pages" , label: text( "pages" ) , value: chosen.pages === "all" ? "" : chosen.pages , maxLength: 500 ,
      placeholder: "1-3, 7, 10-" , help: text( "pages_help" ) };
    if ( action === "split_size" ) {
      return [ { name: "max_mb" , label: text( "max_mb" ) , type: "number" , min: 0.01 , max: 100000 , step: "any" , required: true , value: chosen.max_mb , help: text( "max_mb_help" ) } ];
    }
    if ( action === "split_text" ) {
      return [
        { name: "text" , label: text( "split_text" ) , value: chosen.text , required: true , maxLength: 200 , help: text( "split_text_help" ) },
        { name: "match_case" , label: text( "match_case" ) , type: "checkbox" , value: chosen.match_case },
      ];
    }
    if ( action === "alternate_mix" ) return [ { name: "reverse" , label: text( "mix_reverse" ) , type: "checkbox" , value: chosen.reverse , help: text( "mix_reverse_help" ) } ];
    if ( action === "merge" ) return [ { name: "bookmarks" , label: text( "merge_bookmarks" ) , type: "checkbox" , value: chosen.bookmarks , help: text( "merge_bookmarks_help" ) } ];
    if ( action === "extract_text" ) {
      return [ pagesField , { name: "page_marks" , label: text( "page_marks" ) , type: "checkbox" , value: chosen.page_marks } ];
    }
    if ( action === "images_to_pdf" ) {
      return [
        { name: "page" , label: text( "image_page" ) , type: "select" , value: chosen.page , options: [ "fit" , "a4" , "letter" ].map( ( page ) => (
          { value: page , label: text( "image_page_" + page ) } ) ) },
        { name: "margin" , label: text( "image_margin" ) , type: "number" , min: 0 , max: 100 , step: "any" , value: chosen.margin },
      ];
    }
    if ( action === "crop" ) {
      return [
        ...[ "top" , "right" , "bottom" , "left" ].map( ( side ) => (
          { name: side , label: text( "crop_" + side ) , type: "number" , min: 0 , max: 10000 , step: "any" , value: chosen[ side ] } ) ),
        { name: "unit" , label: text( "crop_unit" ) , type: "select" , value: chosen.unit , options: [ "mm" , "in" , "pt" ].map( ( unit ) => (
          { value: unit , label: text( "crop_unit_" + unit ) } ) ) , help: text( "crop_help" ) },
        pagesField,
      ];
    }
    if ( action === "protect" ) {
      return [
        { name: "open_password" , label: text( "open_password" ) , type: "password" , maxLength: 127 , autocomplete: "new-password" , value: chosen.open_password , help: text( "open_password_help" ) },
        { name: "owner_password" , label: text( "owner_password" ) , type: "password" , maxLength: 127 , autocomplete: "new-password" , value: chosen.owner_password , help: text( "owner_password_help" ) },
        ...[ "allow_print" , "allow_copy" , "allow_edit" ].map( ( name ) => ( { name , label: text( name ) , type: "checkbox" , value: chosen[ name ] } ) ),
      ];
    }
    if ( action === "unprotect" ) {
      return [ { name: "password" , label: text( "password" ) , type: "password" , required: true , maxLength: 127 , autocomplete: "off" , value: chosen.password , help: text( "password_help" ) } ];
    }
    if ( action === "rotate" ) {
      return [
        { name: "angle" , label: I18n.get( "options.angle" ) , type: "select" , value: String( chosen.angle ) , options: [ 90 , 180 , 270 ].map( ( angle ) => (
          { value: String( angle ) , label: I18n.get( "options.angle_" + angle ) } ) ) },
        { name: "pages" , label: I18n.get( "options.pages" ) , value: chosen.pages === "all" ? "" : chosen.pages , maxLength: 500 ,
          placeholder: "1-3, 7, 10-" , help: I18n.get( "options.pages_help" ) },
      ];
    }
    if ( action === "remove_watermarks" ) {
      const fields = [];
      // A chain cannot stop to let someone pick: only a tool screen checks.
      if ( jobs ) {
        fields.push( { name: "mode" , label: I18n.get( "options.wm_mode" ) , type: "select" , value: chosen.mode , options: [ "remove" , "check" ].map( ( mode ) => (
          { value: mode , label: I18n.get( "options.wm_mode_" + mode ) } ) ) } );
      }
      return fields.concat( [
        { name: "min_confidence" , label: I18n.get( "options.wm_confidence" ) , type: "select" , value: String( chosen.min_confidence ) ,
          options: [ 0.3 , 0.5 , 0.8 ].map( ( value ) => ( { value: String( value ) , label: I18n.get( "options.wm_confidence_" + Math.round( value * 100 ) ) } ) ) },
        { name: "phrases" , label: I18n.get( "options.wm_phrases" ) , type: "textarea" , value: ( chosen.phrases || [] ).join( "\n" ) ,
          placeholder: "CONFIDENTIAL" , help: I18n.get( "options.wm_phrases_help" ) },
        { name: "regexes" , label: I18n.get( "options.wm_regexes" ) , type: "textarea" , rows: 2 , value: ( chosen.regexes || [] ).join( "\n" ) ,
          help: I18n.get( "options.wm_regexes_help" ) },
        { name: "builtin" , label: I18n.get( "options.wm_builtin" ) , type: "checkbox" , value: chosen.builtin },
      ] );
    }
    if ( action === "compress" ) {
      return [
        { name: "level" , label: I18n.get( "options.level" ) , type: "select" , value: chosen.level , options: [ "lossless" , "images" ].map( ( level ) => (
          { value: level , label: I18n.get( "options.level_" + level ) } ) ) },
        { name: "image_dpi" , label: I18n.get( "options.image_dpi" ) , type: "number" , min: 50 , max: 600 , value: chosen.image_dpi ,
          help: I18n.get( "options.image_dpi_help" ) },
      ];
    }
    return [];
  },

  // A page list that has to name something: the dialog says so and stays open.
  chosenPages( text ) {
    const pages = String( text || "" ).trim();
    if ( !pages ) throw new Error( I18n.get( "local.errors.pages_needed" ) );
    return pages;
  },

  // What the form answered, as the action's options.
  read( action , values ) {
    if ( this.forms[ action ] ) return this.readForm( action , values );
    if ( action === "split_bookmarks" ) return Object.assign( {} , values , { level: Number( values.level ) } );
    if ( action === "extract_pages" || action === "delete_pages" ) return { pages: this.chosenPages( values.pages ) };
    if ( action === "split_pages" ) {
      return { mode: values.mode , every: Number( values.every ) || 1 , pages: values.mode === "at" ? this.chosenPages( values.pages ) : "" };
    }
    if ( action === "rotate" ) return { angle: Number( values.angle ) , pages: String( values.pages || "" ).trim() || "all" };
    if ( action === "split_size" ) return { max_mb: Number( values.max_mb ) || this.defaults.split_size.max_mb };
    if ( action === "split_text" ) {
      if ( !values.text ) throw new Error( I18n.get( "local.errors.text_needed" ) );
      return values;
    }
    if ( action === "extract_text" ) return { pages: String( values.pages || "" ).trim() || "all" , page_marks: Boolean( values.page_marks ) };
    if ( action === "images_to_pdf" ) return { page: values.page , margin: Number( values.margin ) || 0 };
    if ( action === "crop" ) {
      const sides = Object.fromEntries( [ "top" , "right" , "bottom" , "left" ].map( ( side ) => [ side , Number( values[ side ] ) || 0 ] ) );
      if ( !Object.values( sides ).some( Boolean ) ) throw new Error( I18n.get( "local.errors.margins_needed" ) );
      return Object.assign( sides , { unit: values.unit , pages: String( values.pages || "" ).trim() || "all" } );
    }
    if ( action === "protect" ) {
      if ( !values.open_password && !values.owner_password ) throw new Error( I18n.get( "local.errors.password_needed" ) );
      if ( values.open_password === values.owner_password ) throw new Error( I18n.get( "local.errors.passwords_same" ) );
      return values;
    }
    if ( action === "compress" ) return { level: values.level , image_dpi: Number( values.image_dpi ) || 150 };
    if ( action === "remove_watermarks" ) {
      const lines = ( text ) => String( text || "" ).split( "\n" ).map( ( line ) => line.trim() ).filter( Boolean );
      return {
        mode: values.mode === "check" ? "check" : "remove",
        min_confidence: Number( values.min_confidence ) || 0.5,
        phrases: lines( values.phrases ).slice( 0 , 50 ),
        regexes: lines( values.regexes ).slice( 0 , 20 ),
        builtin: Boolean( values.builtin ),
        detectors: [],
        picked: [],
      };
    }
    return values;
  },

  // The dialog before a tool screen runs action on jobs: its options, or
  // null if it was cancelled.
  async ask( action , jobs , options ) {
    // Nothing to ask (grayscale, repair), or already chosen on the screen
    // (visual combine's pages).
    if ( !this.fields( action , options , jobs ).length ) return this.merged( action , options );
    const prefix = action === "split_bookmarks" ? "split." : "options." + action + "_";
    const joined = jobs.length === 1 && jobs[ 0 ].files ? jobs[ 0 ].files.length : 0;
    const title = joined > 1 ? I18n.get( prefix + "title_many" ).replace( "{count}" , joined ) : jobs.length === 1
      ? I18n.get( prefix + "title_one" ).replace( "{name}" , jobs[ 0 ].file.name )
      : I18n.get( prefix + "title_many" ).replace( "{count}" , jobs.length );
    let chosen = null;
    const answered = await Dom.form( {
      title: title,
      submit: I18n.get( action === "split_bookmarks" ? "split.start" : "options." + action + "_start" ),
      fields: this.fields( action , options , jobs ),
      save: ( values ) => { chosen = this.read( action , values ); },
    } );
    return answered ? chosen : null;
  },
};
