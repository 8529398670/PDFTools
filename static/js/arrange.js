// The list of files a tool joins (merge, alternate mix, visual combine,
// images to PDF), under the drop zone of its screen: drop more to add them,
// put them in order, then Start. js/local.js hands the files over instead of
// starting at once, and runs what start() gives back.
//
// Visual combine goes further: below the files, every page is a tile that can
// be dragged, turned or taken out, with a picture of the page (js/thumbs.js). Pages are read in this browser, even when
// the run will be the server's; a browser that cannot joins whole files.
const Arrange = {
  // { file , info , error , key }, and for visual combine the pages in the
  // order chosen: { key (of the file) , page (from 1) , turn , id }.
  files: [],
  pages: [],
  tool: "",
  count: 0,
  reading: Promise.resolve(),
  dragged: null,

  init() {
    Dom.onPress( Dom.get( "arrange-start" ) , () => this.start() );
    Dom.onPress( Dom.get( "arrange-clear" ) , () => this.clear() );
    Dom.onPress( Dom.get( "arrange-sort" ) , () => this.sort() );
  },

  // The screen changed to tool: what was listed for another one goes.
  show( tool ) {
    if ( tool !== this.tool ) {
      this.tool = tool;
      this.files = [];
      this.pages = [];
    }
    this.paint();
  },

  byPage() {
    return this.tool === "visual_combine" && Local.device().supported;
  },

  limits() {
    return ToolOptions.several[ this.tool ] || [ 1 , 1 ];
  },

  add( files ) {
    const most = this.limits()[ 1 ];
    const room = most - this.files.length;
    if ( files.length > room ) Dom.toast( I18n.get( "arrange.too_many" ).replace( "{count}" , most ) , "error" );
    const added = files.slice( 0 , Math.max( 0 , room ) ).map( ( file ) => ( { file , key: ++this.count , info: null , error: "" } ) );
    this.files.push( ...added );
    this.paint();
    if ( !this.byPage() ) return;
    // One at a time: the worker answers one question at once.
    this.reading = this.reading.then( async () => {
      for ( const one of added ) {
        if ( !this.files.includes( one ) ) continue;
        try {
          one.info = await Local.call( { type: "inspect" , file: one.file , words: true } );
          if ( !this.files.includes( one ) ) continue;
          for ( let page = 1 ; page <= one.info.pages ; page++ ) this.pages.push( { key: one.key , page , turn: 0 , id: ++this.count } );
        } catch ( error ) {
          one.error = error.message;
        }
        this.paint();
      }
    } );
  },

  remove( key ) {
    this.files = this.files.filter( ( one ) => one.key !== key );
    this.pages = this.pages.filter( ( one ) => one.key !== key );
    this.paint();
  },

  clear() {
    this.files = [];
    this.pages = [];
    this.paint();
  },

  sort() {
    this.files.sort( ( a , b ) => a.file.name.localeCompare( b.file.name , undefined , { numeric: true } ) );
    this.paint();
  },

  // Moves the item at from in list to stand at to.
  move( list , from , to ) {
    if ( from === to || to < 0 || to >= list.length ) return;
    list.splice( to , 0 , ...list.splice( from , 1 ) );
    this.paint();
  },

  async start() {
    await this.reading;
    if ( Local.running || !this.ready() ) return;
    let picks = null;
    let files = this.files;
    if ( this.byPage() ) {
      // Files none of whose pages are left are not sent at all.
      files = files.filter( ( one ) => this.pages.some( ( page ) => page.key === one.key ) );
      picks = this.pages.map( ( one ) => ( { file: files.findIndex( ( file ) => file.key === one.key ) + 1 , page: one.page , turn: one.turn } ) );
    }
    Local.startJoined( files.map( ( one ) => one.file ) , picks );
  },

  ready() {
    const [ fewest , most ] = this.limits();
    if ( this.files.length < fewest || this.files.length > most || this.files.some( ( one ) => one.error ) ) return false;
    return !this.byPage() || ( this.pages.length > 0 && this.files.every( ( one ) => one.info ) );
  },

  // ---- showing -----------------------------------------------------------------

  paint() {
    Thumbs.keep( this.byPage() ? this.files.map( ( one ) => one.file ) : [] );
    const joins = Boolean( ToolOptions.several[ this.tool ] );
    const some = joins && this.files.length > 0;
    Dom.show( Dom.get( "local-arrange" ) , some );
    // The drop zone makes room for the list once there is one.
    Dom.get( "local-drop-zone" ).classList.toggle( "drop-zone-small" , some );
    if ( !some ) {
      Dom.clear( Dom.get( "arrange-files" ) );
      Dom.clear( Dom.get( "arrange-pages" ) );
      return;
    }
    const byPage = this.byPage();
    const fewest = this.limits()[ 0 ];
    Dom.text( Dom.get( "arrange-help" ) , this.files.length < fewest
      ? I18n.get( "arrange.need_more" ).replace( "{count}" , fewest )
      : I18n.get( byPage ? "arrange.pages_help" : this.tool === "alternate_mix" ? "arrange.mix_help" : "arrange.files_help" ) );
    Dom.swap( Dom.get( "arrange-files" ) , ...this.files.map( ( one , index ) => this.fileRow( one , index , byPage ) ) );
    Dom.swap( Dom.get( "arrange-pages" ) , ...( byPage ? this.pages.map( ( one , index ) => this.pageTile( one , index ) ) : [] ) );
    Dom.show( Dom.get( "arrange-pages" ) , byPage && this.pages.length > 0 );
    Dom.show( Dom.get( "arrange-sort" ) , !byPage && this.files.length > 2 );
    Dom.text( Dom.get( "arrange-start" ) , I18n.get( "options." + this.tool + "_start" ) );
    this.hold();
  },

  // Start is held while a batch runs, or until there is enough to join.
  hold() {
    [ "arrange-clear" , "arrange-sort" ].forEach( ( id ) => { Dom.get( id ).disabled = Local.running; } );
    Dom.get( "arrange-start" ).disabled = Local.running || !this.ready();
  },

  button( icon , label , run , disabled ) {
    return Dom.el( "button" , {
      class: "btn btn-sm btn-outline-secondary",
      attrs: { type: "button" , "aria-label": label , title: label , ...( disabled ? { disabled: "" } : {} ) },
      children: [ Dom.el( "i" , { class: "bi " + icon , attrs: { "aria-hidden": "true" } } ) ],
      on: { click: run },
    } );
  },

  // Lets element be dragged to another's place in list.
  draggable( element , list , index ) {
    element.draggable = true;
    element.addEventListener( "dragstart" , ( event ) => {
      this.dragged = { list , index };
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData( "text/plain" , String( index ) );
      element.classList.add( "arrange-dragged" );
    } );
    element.addEventListener( "dragend" , () => {
      this.dragged = null;
      element.classList.remove( "arrange-dragged" );
    } );
    const ours = () => this.dragged && this.dragged.list === list;
    element.addEventListener( "dragover" , ( event ) => {
      if ( !ours() ) return;
      event.preventDefault();
      element.classList.add( "arrange-over" );
    } );
    element.addEventListener( "dragleave" , () => element.classList.remove( "arrange-over" ) );
    element.addEventListener( "drop" , ( event ) => {
      if ( !ours() ) return;
      event.preventDefault();
      const from = this.dragged.index;
      this.dragged = null;
      this.move( list , from , index );
    } );
    return element;
  },

  // The mark a file and its pages share: A, B ... Z, AA.
  letter( index ) {
    return ( index >= 26 ? this.letter( Math.floor( index / 26 ) - 1 ) : "" ) + String.fromCharCode( 65 + index % 26 );
  },

  fileRow( one , index , byPage ) {
    const words = one.error ? I18n.get( "local.errors." + one.error ) || one.error
      : byPage && !one.info ? I18n.get( "local.reading" )
        : ( one.info ? I18n.get( "runs.section_pages" ).replace( "{count}" , one.info.pages ) + " · " : "" ) + Files.size( one.file.size );
    const row = Dom.el( "li" , { class: "list-group-item d-flex flex-wrap align-items-center gap-2 px-2" , children: [
      Dom.el( "span" , { class: "badge arrange-mark arrange-mark-" + index % 6 , text: byPage ? this.letter( index ) : String( index + 1 ) } ),
      Dom.el( "span" , { class: "flex-grow-1 text-break" , text: one.file.name } ),
      Dom.el( "span" , { class: "small text-nowrap " + ( one.error ? "text-danger" : "text-body-secondary" ) , text: words } ),
      Dom.el( "div" , { class: "btn-group" , attrs: { role: "group" } , children: [
        ...( byPage ? [] : [
          this.button( "bi-arrow-up" , I18n.get( "chain.up" ) , () => this.move( this.files , index , index - 1 ) , index === 0 ),
          this.button( "bi-arrow-down" , I18n.get( "chain.down" ) , () => this.move( this.files , index , index + 1 ) , index === this.files.length - 1 ),
        ] ),
        this.button( "bi-trash" , I18n.get( "chain.remove" ) , () => this.remove( one.key ) ),
      ] } ),
    ] } );
    // By page, the tiles are what is put in order, not the files.
    return byPage ? row : this.draggable( row , this.files , index );
  },

  pageTile( one , index ) {
    const at = this.files.findIndex( ( file ) => file.key === one.key );
    const source = this.files[ at ];
    const words = source.info.words ? source.info.words[ one.page - 1 ] || "" : "";
    const label = I18n.get( "arrange.page_label" ).replace( "{page}" , one.page ).replace( "{name}" , source.file.name );
    const sheet = Dom.el( "div" , { class: "arrange-sheet" , attrs: { title: label } , children: [
      Dom.el( "div" , { class: "arrange-words" , text: words , attrs: { "aria-hidden": "true" } } ),
    ] } );
    sheet.dataset.turn = String( one.turn );
    Thumbs.show( sheet , source.file , one.page );
    const tile = Dom.el( "li" , { class: "arrange-tile" , attrs: { "aria-label": label } , children: [
      sheet,
      Dom.el( "div" , { class: "small text-nowrap" , children: [
        Dom.el( "span" , { class: "badge arrange-mark arrange-mark-" + at % 6 + " me-1" , text: this.letter( at ) } ),
        Dom.el( "span" , { text: String( one.page ) } ),
      ] } ),
      Dom.el( "div" , { class: "btn-group" , attrs: { role: "group" } , children: [
        this.button( "bi-arrow-left" , I18n.get( "arrange.earlier" ) , () => this.move( this.pages , index , index - 1 ) , index === 0 ),
        this.button( "bi-arrow-clockwise" , I18n.get( "arrange.turn" ) , () => { one.turn = ( one.turn + 90 ) % 360; this.paint(); } ),
        this.button( "bi-trash" , I18n.get( "arrange.leave_out" ) , () => { this.pages.splice( index , 1 ); this.paint(); } ),
        this.button( "bi-arrow-right" , I18n.get( "arrange.later" ) , () => this.move( this.pages , index , index + 1 ) , index === this.pages.length - 1 ),
      ] } ),
    ] } );
    return this.draggable( tile , this.pages , index );
  },
};
